use crate::host_database_tls_settings::HostDatabaseTlsSettings;

/// 原单主机 MySQL 配置及显式 JDBC 表示，不接受明文口令字段。
/// 对应 Java: DataSourceProxy 数据源配置职责。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostDatabaseSettings {
    pub(crate) host: String,
    pub(crate) port: u16,
    pub(crate) user: String,
    pub(crate) password_env: String,
    pub(crate) database: String,
    pub(crate) jdbc_profile: Option<u8>,
    pub(crate) maximum_connections: u32,
    pub(crate) acquire_timeout_ms: u64,
    pub(crate) operation_timeout_ms: u64,
    pub(crate) no_auto_value_on_zero: bool,
    pub(crate) tls: HostDatabaseTlsSettings,
}
