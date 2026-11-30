use crate::HostTransactionMode;
use seata_at::MySqlJdbcProfile;
use seata_db_mysql::{MySqlAtAccessPlan, MySqlDataSource};
use seata_observability::ReadinessDependency;
use std::time::Duration;
use tokio::{
    task::JoinHandle,
    time::{sleep, timeout},
};

/// 串行、有界的原数据源绑定检查拥有者；关闭或丢弃撤销状态并取消任务。
/// 对应 Java: 数据源健康与服务容器生命周期职责；Rust 宿主扩展。
pub(crate) struct HostDatabaseHealth {
    dependency: ReadinessDependency,
    worker: Option<JoinHandle<()>>,
}
impl HostDatabaseHealth {
    /// 参数为原数据源与 JDBC 配置；完成首个有界采样并返回观察任务拥有者。
    pub(crate) async fn start(
        source: MySqlDataSource,
        profile: Option<MySqlJdbcProfile>,
        mode: HostTransactionMode,
        access: Option<(MySqlAtAccessPlan, Duration)>,
        xa_access: Option<Duration>,
        tcc_context: Option<bool>,
    ) -> Self {
        let dependency = ReadinessDependency::new();
        Self::check(
            &source,
            profile,
            mode,
            &access,
            xa_access,
            tcc_context,
            &dependency,
        )
        .await;
        let state = dependency.clone();
        let worker = tokio::spawn(async move {
            loop {
                sleep(Duration::from_secs(1)).await;
                Self::check(
                    &source,
                    profile,
                    mode,
                    &access,
                    xa_access,
                    tcc_context,
                    &state,
                )
                .await;
            }
        });
        Self {
            dependency,
            worker: Some(worker),
        }
    }

    async fn check(
        source: &MySqlDataSource,
        profile: Option<MySqlJdbcProfile>,
        mode: HostTransactionMode,
        access: &Option<(MySqlAtAccessPlan, Duration)>,
        xa_access: Option<Duration>,
        tcc_context: Option<bool>,
        state: &ReadinessDependency,
    ) {
        let duration = access
            .as_ref()
            .map(|(_, duration)| *duration)
            .or(xa_access)
            .unwrap_or(Duration::from_secs(2));
        let check = async {
            match (mode, profile, access) {
                (HostTransactionMode::At, Some(profile), Some((plan, _))) => {
                    source.verify_at_rm_access(profile, plan).await
                }
                (HostTransactionMode::Xa, _, _) if xa_access.is_some() => {
                    Self::verify_xa_access(source, xa_access.unwrap_or(duration)).await
                }
                _ => Self::verify_binding(source, profile, mode, tcc_context).await,
            }
        };
        let started = tokio::time::Instant::now();
        if matches!(timeout(duration, check).await, Ok(Ok(()))) && started.elapsed() < duration {
            state.mark_healthy_for(duration + Duration::from_secs(1));
        } else {
            state.mark_unhealthy();
        }
    }

    /// 参数为原数据源、AT 可选配置和明确资源模式；只核对所选模式绑定，不产生分支权限。
    pub(crate) async fn verify_binding(
        source: &MySqlDataSource,
        profile: Option<MySqlJdbcProfile>,
        mode: HostTransactionMode,
        tcc_context: Option<bool>,
    ) -> Result<(), seata_db_mysql::DbError> {
        match mode {
            HostTransactionMode::At => match profile {
                Some(profile) => source.verify_at_binding(profile).await,
                None => Err(seata_db_mysql::DbError::Invalid {
                    reason: "AT host requires JDBC profile",
                }),
            },
            HostTransactionMode::Tcc => {
                #[cfg(feature = "tcc")]
                {
                    let required = tcc_context.ok_or(seata_db_mysql::DbError::Invalid {
                        reason: "TCC business binding schema required",
                    })?;
                    source.verify_tcc_binding(required).await
                }
                #[cfg(not(feature = "tcc"))]
                {
                    let _ = tcc_context;
                    Err(seata_db_mysql::DbError::Unsupported {
                        feature: "TCC host feature disabled",
                    })
                }
            }
            HostTransactionMode::Xa => {
                #[cfg(feature = "xa")]
                {
                    seata_db_mysql::MySqlXaResourceManager::new(source.clone())?
                        .verify_binding()
                        .await
                }
                #[cfg(not(feature = "xa"))]
                {
                    Err(seata_db_mysql::DbError::Unsupported {
                        feature: "XA host feature disabled",
                    })
                }
            }
        }
    }

    /// 参数为原数据源与显式权限期限；检查固定 XA 二阶段访问，不发起原生结束。
    pub(crate) async fn verify_xa_access(
        source: &MySqlDataSource,
        duration: Duration,
    ) -> Result<(), seata_db_mysql::DbError> {
        #[cfg(feature = "xa")]
        {
            seata_db_mysql::MySqlXaResourceManager::new(source.clone())?
                .verify_rm_access(duration)
                .await
        }
        #[cfg(not(feature = "xa"))]
        {
            let _ = (source, duration);
            Err(seata_db_mysql::DbError::Unsupported {
                feature: "XA host feature disabled",
            })
        }
    }

    /// 无参数；返回不含数据源或任务权限的就绪依赖采样。
    pub(crate) fn dependency(&self) -> ReadinessDependency {
        self.dependency.clone()
    }

    /// 消耗拥有者；先撤销采样，再取消并等待观察任务，禁止后台继续占用连接。
    pub(crate) async fn shutdown(mut self) {
        self.dependency.close();
        if let Some(worker) = self.worker.take() {
            worker.abort();
            let _ = worker.await;
        }
    }
}
impl Drop for HostDatabaseHealth {
    fn drop(&mut self) {
        self.dependency.close();
        if let Some(worker) = self.worker.take() {
            worker.abort();
        }
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::HostDatabaseHealth;
    use seata_observability::ReadinessDependency;
    use std::time::Duration;

    async fn owner() -> (
        HostDatabaseHealth,
        tokio::sync::oneshot::Receiver<()>,
        ReadinessDependency,
    ) {
        let dependency = ReadinessDependency::new();
        assert!(dependency.mark_healthy_for(Duration::from_secs(30)));
        let (sender, receiver) = tokio::sync::oneshot::channel();
        let worker = tokio::spawn(async move {
            let _owned = sender;
            std::future::pending::<()>().await;
        });
        (
            HostDatabaseHealth {
                dependency: dependency.clone(),
                worker: Some(worker),
            },
            receiver,
            dependency,
        )
    }

    #[tokio::test]
    async fn shutdown_waits_for_observer_and_permanently_revokes_success() {
        let (owner, stopped, dependency) = owner().await;
        owner.shutdown().await;
        assert!(tokio::time::timeout(Duration::from_secs(1), stopped)
            .await
            .unwrap()
            .is_err());
        assert!(!dependency.is_ready());
        assert!(!dependency.mark_healthy_for(Duration::from_secs(30)));
    }

    #[tokio::test]
    async fn drop_cancels_observer_and_permanently_revokes_success() {
        let (owner, stopped, dependency) = owner().await;
        drop(owner);
        assert!(tokio::time::timeout(Duration::from_secs(1), stopped)
            .await
            .unwrap()
            .is_err());
        assert!(!dependency.is_ready());
        assert!(!dependency.mark_healthy_for(Duration::from_secs(30)));
    }
}
