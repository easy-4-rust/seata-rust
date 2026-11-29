use std::path::PathBuf;

/// 显式 TC SAN、DER 根集和客户端身份路径，不提供跳过验证选项。
/// 对应 Java: Netty 客户端 SSL 配置职责。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostTlsSettings {
    pub(crate) server_name: String,
    pub(crate) roots_der: Vec<PathBuf>,
    pub(crate) certificate_chain_der: Vec<PathBuf>,
    pub(crate) private_key_der: PathBuf,
}
