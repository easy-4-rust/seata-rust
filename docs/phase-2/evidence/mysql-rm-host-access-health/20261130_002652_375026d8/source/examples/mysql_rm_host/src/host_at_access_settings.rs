/// 显式业务权限采样的静态清单与期限；不含 SQL 或凭据。
/// 对应 Java: 无直接对象；Rust 宿主部署健康配置扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostAtAccessSettings {
    pub(crate) business_tables: Vec<String>,
    pub(crate) check_timeout_ms: u64,
}
