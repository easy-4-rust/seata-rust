use std::net::SocketAddr;

/// 认证回环指标/健康地址及令牌引用，不保存 JSON 明文令牌。
/// 对应 Java: 客户端监控部署职责。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostMetricsSettings {
    pub(crate) address: SocketAddr,
    pub(crate) token_env: String,
}
