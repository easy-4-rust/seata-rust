use crate::host_resources::HostResources;
use crate::{host_database_health::HostDatabaseHealth, HostConfig, HostError};
use seata_client::SeataClient;
use seata_db_mysql::MySqlDataSource;
use seata_observability::{MetricsExporter, MetricsSources, ReadinessMonitor};
use seata_rm::{FileBranchStore, ResourceCatalog};
use std::net::SocketAddr;

/// 拥有真实 MySQL、持久 RM、登记客户端及回环探针的进程资源。
/// 对应 Java: 客户端资源管理器与服务容器生命周期职责；Rust 宿主扩展。
pub struct MySqlRmHost {
    source: MySqlDataSource,
    client: SeataClient,
    exporter: MetricsExporter,
    readiness: ReadinessMonitor,
    database_health: HostDatabaseHealth,
}
impl MySqlRmHost {
    /// 参数为静态校验资产；返回全部角色登记与指标绑定完成的宿主，失败独立清理已有资源。
    pub async fn start(config: HostConfig) -> Result<Self, HostError> {
        Self::start_controlled(config, crate::HostStartupControl::new()).await
    }
    /// 参数为静态配置和一次性启动控制器；返回完整宿主或实际清理后的初始化错误。
    /// 关闭仅在资源获取步骤之间检查，不取消当前 I/O，不把请求停止当作已释放资源。
    pub async fn start_controlled(
        config: HostConfig,
        control: crate::HostStartupControl,
    ) -> Result<Self, HostError> {
        Self::start_with_resources(config, control, HostResources::Default).await
    }
    /// 参数为专用 TCC 配置和完整业务绑定；返回登记全部原动作且绑定健康的宿主。
    #[cfg(feature = "tcc")]
    pub async fn start_tcc(
        config: HostConfig,
        actions: Vec<crate::HostTccAction>,
    ) -> Result<Self, HostError> {
        Self::start_tcc_controlled(config, actions, crate::HostStartupControl::new()).await
    }
    /// 参数为专用 TCC 配置、真实动作集合及一次性控制器；所有失败保留原关闭/取消清理语义。
    #[cfg(feature = "tcc")]
    pub async fn start_tcc_controlled(
        config: HostConfig,
        actions: Vec<crate::HostTccAction>,
        control: crate::HostStartupControl,
    ) -> Result<Self, HostError> {
        Self::start_with_resources(config, control, HostResources::Tcc(actions)).await
    }
    async fn start_with_resources(
        config: HostConfig,
        control: crate::HostStartupControl,
        resources: HostResources,
    ) -> Result<Self, HostError> {
        control.claim()?;
        match Self::start_owned(config, &control, resources).await {
            Ok(host) => {
                if control.finish() {
                    Ok(host)
                } else {
                    Err(control
                        .cancel_and_wait(
                            std::future::ready(Ok(host)),
                            HostError::runtime("startup_cancelled"),
                        )
                        .await)
                }
            }
            Err(error) => {
                control.finish();
                Err(error)
            }
        }
    }
    async fn start_owned(
        config: HostConfig,
        control: &crate::HostStartupControl,
        resources: HostResources,
    ) -> Result<Self, HostError> {
        if control.is_closed() {
            return Err(HostError::runtime("startup_cancelled"));
        }
        let tcc_context = resources.validate(config.transaction_mode)?;
        let source = MySqlDataSource::connect(config.database)
            .await
            .map_err(|_| HostError::runtime("database_connect"))?;
        if control.is_closed() {
            return Err(cancel_source(source).await);
        }
        if HostDatabaseHealth::verify_binding(
            &source,
            config.profile,
            config.transaction_mode,
            tcc_context,
        )
        .await
        .is_err()
        {
            let mut error = HostError::runtime("database_binding");
            error.database_cleanup_failed = source.close().await.is_err();
            return Err(error);
        }
        if control.is_closed() {
            return Err(cancel_source(source).await);
        }
        if let Some(duration) = config.xa_permissions {
            if HostDatabaseHealth::verify_xa_access(&source, duration)
                .await
                .is_err()
            {
                let mut error = HostError::runtime("database_permissions");
                error.database_cleanup_failed = source.close().await.is_err();
                return Err(error);
            }
        }
        if control.is_closed() {
            return Err(cancel_source(source).await);
        }
        let catalog = ResourceCatalog::new(resources.capacity(), 32767)
            .map_err(|_| HostError::runtime("resource_catalog"));
        let catalog = match catalog {
            Ok(catalog) => catalog,
            Err(mut error) => {
                error.database_cleanup_failed = source.close().await.is_err();
                return Err(error);
            }
        };
        let registration = resources
            .build(&source, config.transaction_mode, config.profile)
            .map_err(|_| HostError::runtime("resource_manager"))
            .and_then(|managers| {
                for manager in managers {
                    catalog
                        .register(manager)
                        .map_err(|_| HostError::runtime("resource_catalog"))?;
                }
                Ok(())
            });
        if let Err(mut error) = registration {
            drop(catalog);
            error.database_cleanup_failed = source.close().await.is_err();
            return Err(error);
        }
        let store = match FileBranchStore::open(config.journal_path, config.journal_options).await {
            Ok(store) => store,
            Err(_) => {
                drop(catalog);
                let mut error = HostError::runtime("journal_open");
                error.database_cleanup_failed = source.close().await.is_err();
                return Err(error);
            }
        };
        if control.is_closed() {
            drop(store);
            drop(catalog);
            return Err(cancel_source(source).await);
        }
        let mut builder = config.client.builder().resources(catalog, store);
        if let Some(extra) = config.extra_data {
            builder = builder.registration_extra_data(extra);
        }
        if let Some(scope) = config.owner_stop_scope {
            builder = builder.launcher_stop_scope(scope);
        }
        if let Some(tls) = config.tls {
            builder = builder.transport_tls(tls);
        }
        let client = match builder.start().await {
            Ok(client) => client,
            Err(cause) => {
                let mut error = HostError::runtime("client_start");
                error.client_cleanup_failed = cause.shutdown_error().is_some()
                    || cause
                        .build_error()
                        .is_some_and(|e| e.tm_error().is_some() && e.rm_error().is_some());
                error.database_cleanup_failed = source.close().await.is_err();
                return Err(error);
            }
        };
        if control.is_closed() {
            let mut error = HostError::runtime("startup_cancelled");
            error.client_cleanup_failed = client.shutdown().await.is_err();
            error.database_cleanup_failed = source.close().await.is_err();
            return Err(error);
        }
        let database_health = HostDatabaseHealth::start(
            source.clone(),
            config.profile,
            config.transaction_mode,
            config.at_permissions,
            config.xa_permissions,
            tcc_context,
        )
        .await;
        if control.is_closed() {
            database_health.shutdown().await;
            let mut error = HostError::runtime("startup_cancelled");
            error.client_cleanup_failed = client.shutdown().await.is_err();
            error.database_cleanup_failed = source.close().await.is_err();
            return Err(error);
        }
        let readiness = ReadinessMonitor::new(client.readiness_sampler())
            .with_dependency(database_health.dependency());
        let mut sources = MetricsSources::new(
            client
                .transaction_manager()
                .map(|tm| tm.connection_sampler()),
            client.resource_manager().map(|rm| rm.connection_sampler()),
        )
        .with_readiness(readiness.clone());
        if config.transaction_mode == crate::HostTransactionMode::At {
            sources = sources
                .with_mysql_recovery(source.recovery_metrics_sampler())
                .with_mysql_undo(source.undo_metrics_sampler())
                .with_mysql_phase_one(source.phase_one_metrics_sampler());
        }
        if let Some(logs) = config.log_sampler {
            sources = sources.with_structured_logs(logs);
        }
        if let Some(tm) = client.transaction_manager() {
            sources = sources.with_tm_calls(tm.metrics_sampler());
        }
        if let Some(rm) = client.resource_manager() {
            sources = sources
                .with_rm_branches(rm.metrics_sampler())
                .with_rm_calls(rm.call_metrics_sampler());
        }
        let exporter = match MetricsExporter::start(config.metrics, sources).await {
            Ok(exporter) => exporter,
            Err(_) => {
                readiness.close();
                database_health.shutdown().await;
                let mut error = HostError::runtime("metrics_start");
                error.client_cleanup_failed = client.shutdown().await.is_err();
                error.database_cleanup_failed = source.close().await.is_err();
                return Err(error);
            }
        };
        Ok(Self {
            source,
            client,
            exporter,
            readiness,
            database_health,
        })
    }
    /// 无参数；返回实际探针地址，不包含令牌或业务身份。
    pub fn local_addr(&self) -> SocketAddr {
        self.exporter.local_addr()
    }
    /// 消耗宿主；先撤销就绪，再独立关闭客户端、探针和数据库，不修改 Pending 的事务结论。
    pub async fn shutdown(self) -> Result<(), HostError> {
        self.readiness.close();
        self.database_health.shutdown().await;
        let mut error = HostError::runtime("shutdown");
        error.client_cleanup_failed = self.client.shutdown().await.is_err();
        error.metrics_cleanup_failed = self.exporter.shutdown().await.is_err();
        error.database_cleanup_failed = self.source.close().await.is_err();
        if error.client_cleanup_failed
            || error.metrics_cleanup_failed
            || error.database_cleanup_failed
        {
            Err(error)
        } else {
            Ok(())
        }
    }
}

// 尚未登记客户端时显式关闭原数据源，避免把 Future 丢弃当作异步清理完成。
async fn cancel_source(source: MySqlDataSource) -> HostError {
    let mut error = HostError::runtime("startup_cancelled");
    error.database_cleanup_failed = source.close().await.is_err();
    error
}
