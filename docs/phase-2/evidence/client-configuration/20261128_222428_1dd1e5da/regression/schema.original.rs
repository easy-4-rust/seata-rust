use crate::client_callback_config::ClientCallbackConfig;
use crate::client_frame_config::ClientFrameConfig;
use crate::client_identity_config::ClientIdentityConfig;
use crate::client_network_config::ClientNetworkConfig;
use crate::client_role_config::ClientRoleConfig;
use crate::client_transport_config::ClientTransportConfig;
/// 只用于受限反序列化的完整文档；必须通过 ClientConfig 校验后使用。
/// 对应 Java: Configuration 配置职责；Rust schema_version=1 文档。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ClientConfigDocument {
    pub(crate) schema_version: u16,
    pub(crate) roles: ClientRoleConfig,
    pub(crate) transport: ClientTransportConfig,
    pub(crate) startup_timeout_ms: u64,
    pub(crate) identity: ClientIdentityConfig,
    pub(crate) network: ClientNetworkConfig,
    pub(crate) frames: ClientFrameConfig,
    pub(crate) callbacks: ClientCallbackConfig,
}
