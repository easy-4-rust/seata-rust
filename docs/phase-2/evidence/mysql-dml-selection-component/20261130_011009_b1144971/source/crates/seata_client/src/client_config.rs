use crate::client_config_document::ClientConfigDocument;
use crate::client_identity_config::ClientIdentityConfig;
use crate::client_role_config::ClientRoleConfig;
use crate::client_transport_config::ClientTransportConfig;
use crate::{ClientConfigError, SeataClient, SeataClientBuilder};
use seata_protocol::{v1::FrameLimits, PayloadLimits};
use seata_rm::{FileBranchStore, ResourceCatalog};
use seata_transport::{
    ConnectionConfig, ConnectionIdleConfig, ConnectionPoolConfig, ReconnectPolicy,
    RegistrationIdentity,
};
use std::fmt;
use std::time::Duration;

/// 完整校验后的部署配置；无文件/环境读取，不包含运行时凭据或资源拥有者。
/// 对应 Java: Configuration 与 NettyClientConfig 的组合配置职责；Rust 文档入口。
#[derive(Clone)]
pub struct ClientConfig {
    connection: ConnectionPoolConfig,
    identity: ClientIdentityConfig,
    roles: ClientRoleConfig,
    transport: ClientTransportConfig,
    request_timeout: Duration,
    registration_timeout: Duration,
    callback_timeout: Duration,
    startup_timeout: Duration,
    maximum_workers: usize,
    maximum_batch: usize,
}

/// ClientConfig 的伴随构建器；运行时资产显式注入，与文档角色/传输策略核对。
/// 对应 Java: GlobalTransactionScanner 初始化职责；Rust 启动资产与配置组合。
pub struct ClientConfigBuilder {
    config: ClientConfig,
    extra_data: Option<String>,
    resources: Option<(ResourceCatalog, FileBranchStore)>,
    owner_stop_scope: Option<[u8; 32]>,
    #[cfg(feature = "tls")]
    tls: Option<seata_transport::TlsClientConfig>,
}

impl ClientConfig {
    /// 无参数；返回已校验文档是否启用 TM，应用无需重复解析原 JSON。
    pub fn tm_enabled(&self) -> bool {
        self.roles.tm()
    }
    /// 无参数；返回是否需要注入 RM 目录与专属日志，不授予资源执行能力。
    pub fn rm_enabled(&self) -> bool {
        self.roles.rm()
    }
    /// 无参数；返回是否需要应用独立提供 mTLS 材料，不读取证书或私钥。
    pub fn requires_tls(&self) -> bool {
        matches!(self.transport, ClientTransportConfig::MutualTls)
    }
    /// 参数为最多 64 KiB 的单份 UTF-8 JSON；返回已校验配置，错误不回显原文。
    /// 不读取文件、环境或 DNS，也不创建网络任务；未知/重复字段与尾随内容均拒绝。
    pub fn from_json(bytes: &[u8]) -> Result<Self, ClientConfigError> {
        if bytes.is_empty() || bytes.len() > 65_536 {
            return Err(ClientConfigError::invalid(
                "client configuration document exceeds byte budget or is empty",
            ));
        }
        let value: ClientConfigDocument = serde_json::from_slice(bytes).map_err(|error| {
            let mut result = ClientConfigError::invalid("invalid client configuration document");
            result.position = Some((error.line(), error.column()));
            result
        })?;
        if value.schema_version != 1 {
            return Err(ClientConfigError::invalid(
                "unsupported client configuration schema",
            ));
        }
        #[cfg(not(feature = "tls"))]
        if matches!(value.transport, ClientTransportConfig::MutualTls) {
            return Err(ClientConfigError::invalid(
                "configured mutual TLS requires the tls feature",
            ));
        }
        RegistrationIdentity::new(
            value.identity.version.clone(),
            value.identity.application_id.clone(),
            value.identity.transaction_service_group.clone(),
            None,
        )
        .map_err(|_| ClientConfigError::invalid("invalid configured registration identity"))?;
        let identity = value.identity;
        let frames = value.frames;
        let payload = PayloadLimits::new(
            frames.maximum_payload_bytes,
            frames.maximum_batch_children,
            frames.maximum_payload_nodes,
            frames.maximum_nesting_depth,
        )
        .map_err(|_| ClientConfigError::invalid("invalid configured payload limits"))?;
        let frames = FrameLimits::new(
            frames.maximum_frame_bytes,
            frames.maximum_head_bytes,
            frames.maximum_header_entries,
            payload,
        )
        .map_err(|_| ClientConfigError::invalid("invalid configured frame limits"))?;
        let network = value.network;
        let mut channel = ConnectionConfig::new(
            frames,
            network.maximum_pending,
            duration(network.connect_timeout_ms)?,
            duration(network.write_timeout_ms)?,
        )
        .map_err(|_| ClientConfigError::invalid("invalid configured connection limits"))?;
        if let Some(idle) = network.idle {
            channel = channel.with_idle(
                ConnectionIdleConfig::new(
                    duration(idle.writer_idle_ms)?,
                    duration(idle.reader_idle_ms)?,
                )
                .map_err(|_| ClientConfigError::invalid("invalid configured idle limits"))?,
            );
        }
        let endpoint = network.endpoint.parse().map_err(|_| {
            ClientConfigError::invalid("configured TC endpoint must be a numeric socket address")
        })?;
        let reconnect = ReconnectPolicy::new(
            duration(network.reconnect_initial_ms)?,
            duration(network.reconnect_maximum_ms)?,
            duration(network.reconnect_stable_ms)?,
        )
        .map_err(|_| ClientConfigError::invalid("invalid configured reconnect limits"))?;
        let connection = ConnectionPoolConfig::new(
            endpoint,
            channel,
            network.maximum_connections,
            network.maximum_inbound,
            reconnect,
        )
        .map_err(|_| ClientConfigError::invalid("invalid configured connection pool"))?;
        let callback = value.callbacks;
        if !(1..=4096).contains(&callback.maximum_workers)
            || !(1..=256).contains(&callback.maximum_batch)
        {
            return Err(ClientConfigError::invalid(
                "invalid configured callback limits",
            ));
        }
        Ok(Self {
            connection,
            identity,
            roles: value.roles,
            transport: value.transport,
            request_timeout: duration(network.request_timeout_ms)?,
            registration_timeout: duration(network.registration_timeout_ms)?,
            callback_timeout: duration(callback.timeout_ms)?,
            startup_timeout: duration(value.startup_timeout_ms)?,
            maximum_workers: callback.maximum_workers,
            maximum_batch: callback.maximum_batch,
        })
    }
    /// 消费已校验配置，返回尚未注入凭据/资源/TLS 的构建器，不执行 I/O。
    pub fn builder(self) -> ClientConfigBuilder {
        ClientConfigBuilder {
            config: self,
            extra_data: None,
            resources: None,
            owner_stop_scope: None,
            #[cfg(feature = "tls")]
            tls: None,
        }
    }
}

impl ClientConfigBuilder {
    /// 参数为原生登记 extraData；返回构建器，默认 None 与显式空串不合并。
    pub fn registration_extra_data(mut self, value: String) -> Self {
        self.extra_data = Some(value);
        self
    }
    /// 参数为原目录与本实例专属日志；返回构建器，仅配置了 RM 的角色可接受。
    pub fn resources(mut self, catalog: ResourceCatalog, store: FileBranchStore) -> Self {
        self.resources = Some((catalog, store));
        self
    }
    /// 参数为原 TM 部署停止证明信任域；返回构建器，不产生恢复控制权限。
    pub fn launcher_stop_scope(mut self, scope: [u8; 32]) -> Self {
        self.owner_stop_scope = Some(scope);
        self
    }
    /// 参数为应用独立构造的 TLS 身份/信任；返回构建器，必须与文档 mutual_tls 策略一致。
    #[cfg(feature = "tls")]
    pub fn transport_tls(mut self, tls: seata_transport::TlsClientConfig) -> Self {
        self.tls = Some(tls);
        self
    }
    /// 消费配置及运行时资产，等待所有启用角色登记 ready 后返回原客户端。
    /// 需要启用 I/O/时间的 Tokio 运行时；失败后清理另按原管理器关闭预算执行。
    pub async fn start(self) -> Result<SeataClient, ClientConfigError> {
        let (builder, timeout) = self.into_client_builder()?;
        let deadline = tokio::time::Instant::now()
            .checked_add(timeout)
            .ok_or_else(|| {
                ClientConfigError::invalid("positive finite client startup budget required")
            })?;
        let client = builder.build().await.map_err(|error| {
            let mut result = ClientConfigError::invalid("configured client owner startup failed");
            result.build = Some(Box::new(error));
            result
        })?;
        match client.readiness_sampler().wait_until(deadline).await {
            Ok(_) => Ok(client),
            Err(error) => {
                let mut result =
                    ClientConfigError::invalid("configured client registration readiness failed");
                result.readiness = Some(error);
                result.shutdown = client.shutdown().await.err().map(Box::new);
                Err(result)
            }
        }
    }
    fn into_client_builder(self) -> Result<(SeataClientBuilder, Duration), ClientConfigError> {
        let config = self.config;
        if config.roles.rm() != self.resources.is_some() {
            return Err(ClientConfigError::invalid(
                "configured RM role and runtime resources must match",
            ));
        }
        if !config.roles.tm() && self.owner_stop_scope.is_some() {
            return Err(ClientConfigError::invalid(
                "TM stop scope requires the configured TM role",
            ));
        }
        let identity = RegistrationIdentity::new(
            config.identity.version,
            config.identity.application_id,
            config.identity.transaction_service_group,
            self.extra_data,
        )
        .map_err(|_| ClientConfigError::invalid("invalid runtime registration credentials"))?;
        let mut builder = SeataClient::builder(config.connection, identity)
            .request_timeout(config.request_timeout)
            .registration_timeout(config.registration_timeout)
            .callback_timeout(config.callback_timeout)
            .maximum_workers(config.maximum_workers)
            .maximum_batch(config.maximum_batch);
        if config.roles.tm() {
            builder = builder.enable_tm();
        }
        if let Some((catalog, store)) = self.resources {
            builder = builder.enable_rm(catalog, store);
        }
        if let Some(scope) = self.owner_stop_scope {
            builder = builder.launcher_stop_scope(scope);
        }
        builder = match config.transport {
            ClientTransportConfig::Plaintext => {
                #[cfg(feature = "tls")]
                if self.tls.is_some() {
                    return Err(ClientConfigError::invalid(
                        "TLS material conflicts with configured plaintext transport",
                    ));
                }
                builder.allow_plaintext()
            }
            ClientTransportConfig::MutualTls => {
                #[cfg(feature = "tls")]
                {
                    builder.transport_tls(self.tls.ok_or_else(|| {
                        ClientConfigError::invalid(
                            "configured mutual TLS requires runtime TLS material",
                        )
                    })?)
                }
                #[cfg(not(feature = "tls"))]
                {
                    return Err(ClientConfigError::invalid(
                        "configured mutual TLS requires the tls feature",
                    ));
                }
            }
        };
        Ok((builder, config.startup_timeout))
    }
}
fn duration(milliseconds: u64) -> Result<Duration, ClientConfigError> {
    let value = Duration::from_millis(milliseconds);
    if value.is_zero() || std::time::Instant::now().checked_add(value).is_none() {
        Err(ClientConfigError::invalid(
            "configured time budgets must be positive and finite",
        ))
    } else {
        Ok(value)
    }
}
impl fmt::Debug for ClientConfig {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ClientConfig")
            .field("connection", &self.connection)
            .field("identity", &self.identity)
            .field("roles", &self.roles)
            .field("transport", &self.transport)
            .field("startup_timeout", &self.startup_timeout)
            .finish_non_exhaustive()
    }
}
impl fmt::Debug for ClientConfigBuilder {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ClientConfigBuilder")
            .field("config", &self.config)
            .field(
                "extra_data_bytes",
                &self.extra_data.as_ref().map(String::len),
            )
            .field("resources_present", &self.resources.is_some())
            .field("stop_scope_present", &self.owner_stop_scope.is_some())
            .finish_non_exhaustive()
    }
}
