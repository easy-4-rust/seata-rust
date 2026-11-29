use crate::client_idle_config::ClientIdleConfig;
/// 连接池与请求的明确预算；所有时长以整数毫秒表达。
/// 对应 Java: NettyClientConfig 连接/请求设置；Rust 文档内部对象。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ClientNetworkConfig {
    pub(crate) endpoint: String,
    pub(crate) maximum_connections: usize,
    pub(crate) maximum_inbound: usize,
    pub(crate) maximum_pending: usize,
    pub(crate) connect_timeout_ms: u64,
    pub(crate) write_timeout_ms: u64,
    pub(crate) request_timeout_ms: u64,
    pub(crate) registration_timeout_ms: u64,
    pub(crate) reconnect_initial_ms: u64,
    pub(crate) reconnect_maximum_ms: u64,
    pub(crate) reconnect_stable_ms: u64,
    pub(crate) idle: Option<ClientIdleConfig>,
}
