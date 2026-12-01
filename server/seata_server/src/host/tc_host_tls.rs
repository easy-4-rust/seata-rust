use super::tc_host_input::read;
use crate::{TcHostError, TcTlsConfig};
use std::path::Path;
/// 有界 DER 文件配置；加载后仅保留已校验 TLS 上下文。
/// 对应 Java: NettyServerBootstrap 入站 pipeline 职责；mTLS 为 Rust 扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostTls {
    client_ca_der_files: Vec<String>,
    certificate_der_files: Vec<String>,
    private_key_der_file: String,
}
impl TcHostTls {
    pub(super) fn build(self, base: &Path) -> Result<TcTlsConfig, TcHostError> {
        if self.client_ca_der_files.is_empty()
            || self.client_ca_der_files.len() > 32
            || self.certificate_der_files.is_empty()
            || self.certificate_der_files.len() > 32
        {
            return Err(TcHostError::Invalid);
        }
        let roots = self
            .client_ca_der_files
            .iter()
            .map(|p| read(base, p, 65536))
            .collect::<Result<Vec<_>, _>>()?;
        let chain = self
            .certificate_der_files
            .iter()
            .map(|p| read(base, p, 65536))
            .collect::<Result<Vec<_>, _>>()?;
        TcTlsConfig::new(roots, chain, read(base, &self.private_key_der_file, 65536)?)
            .map_err(|_| TcHostError::Invalid)
    }
}
