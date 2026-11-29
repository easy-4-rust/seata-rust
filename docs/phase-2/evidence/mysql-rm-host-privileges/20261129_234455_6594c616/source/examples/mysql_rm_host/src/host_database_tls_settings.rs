use std::path::PathBuf;

/// 数据库 TLS 策略，与 TC mTLS 材料分离；默认校验服务器身份。
/// 对应 Java: JDBC SSL 配置职责。
#[derive(serde::Deserialize)]
#[serde(tag = "mode", rename_all = "snake_case", deny_unknown_fields)]
pub(crate) enum HostDatabaseTlsSettings {
    VerifyIdentity {
        ca_pem: Option<PathBuf>,
        client_certificate_pem: Option<PathBuf>,
        client_private_key_pem: Option<PathBuf>,
    },
    InsecureLoopback,
}
