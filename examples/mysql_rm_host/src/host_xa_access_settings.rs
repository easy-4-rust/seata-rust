/// 显式 XA 二阶段权限健康采样期限；不接收 SQL、业务表或凭据。
/// 对应 Java: 无直接对象；Rust 正常宿主部署配置扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostXaAccessSettings {
    pub(crate) check_timeout_ms: u64,
}
