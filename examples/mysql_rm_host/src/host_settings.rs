use crate::{
    host_database_settings::HostDatabaseSettings, host_journal_settings::HostJournalSettings,
    host_metrics_settings::HostMetricsSettings, host_tls_settings::HostTlsSettings,
};

/// 非秘密宿主 JSON 文档，所有环境变量仅由显式字段引用。
/// 对应 Java: 服务部署配置职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostSettings {
    pub(crate) schema_version: u8,
    #[serde(default)]
    pub(crate) transaction_mode: crate::HostTransactionMode,
    pub(crate) database: HostDatabaseSettings,
    pub(crate) journal: HostJournalSettings,
    pub(crate) metrics: HostMetricsSettings,
    pub(crate) structured_logs: Option<crate::host_logging_settings::HostLoggingSettings>,
    pub(crate) tc_tls: Option<HostTlsSettings>,
    pub(crate) registration_extra_data_env: Option<String>,
    pub(crate) owner_stop_scope_env: Option<String>,
    pub(crate) xa_permissions: Option<crate::host_xa_access_settings::HostXaAccessSettings>,
    pub(crate) at_permissions: Option<crate::host_at_access_settings::HostAtAccessSettings>,
}
