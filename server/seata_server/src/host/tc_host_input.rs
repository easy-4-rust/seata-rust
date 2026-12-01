use super::{
    tc_host_budgets::TcHostBudgets, tc_host_credential::TcHostCredential,
    tc_host_database::TcHostDatabase, tc_host_retry::TcHostRetry, tc_host_tls::TcHostTls,
};
use crate::{TcAccessPolicy, TcHost, TcHostError};
use std::{
    fs::File,
    io::Read,
    path::{Path, PathBuf},
    time::Duration,
};
/// 版本化宿主 JSON 输入；未知和重复字段拒绝，不派生可能泄露秘密的 Debug。
/// 对应 Java: Server 启动参数装配职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostInput {
    schema_version: u32,
    listen: std::net::SocketAddr,
    mysql: TcHostDatabase,
    tls: TcHostTls,
    credentials: Vec<TcHostCredential>,
    budgets: TcHostBudgets,
    retry: TcHostRetry,
}
impl TcHostInput {
    pub(super) fn build(self, base: &Path) -> Result<TcHost, TcHostError> {
        if self.schema_version != 1
            || self.credentials.is_empty()
            || self.credentials.len() > 128
            || self.retry.concurrent > self.budgets.database_connections as usize
        {
            return Err(TcHostError::Invalid);
        }
        let config = self.budgets.build(self.listen)?;
        let policy = TcAccessPolicy::new(
            self.credentials
                .into_iter()
                .map(|c| c.build(base))
                .collect::<Result<Vec<_>, _>>()?,
        )
        .map_err(|_| TcHostError::Invalid)?;
        Ok(TcHost {
            database: self.mysql.build(base)?,
            tls: self.tls.build(base)?,
            config,
            policy,
            retry: self.retry.build()?,
            database_connections: self.budgets.database_connections,
            shutdown_timeout: Duration::from_millis(self.budgets.shutdown_timeout_ms),
            address: self.listen,
        })
    }
}
pub(super) fn read(base: &Path, value: &str, maximum: usize) -> Result<Vec<u8>, TcHostError> {
    if value.is_empty() || value.len() > 4096 {
        return Err(TcHostError::Invalid);
    }
    let path = PathBuf::from(value);
    let path = if path.is_absolute() {
        path
    } else {
        base.join(path)
    };
    let mut data = Vec::new();
    File::open(path)
        .map_err(|_| TcHostError::Io)?
        .take(maximum as u64 + 1)
        .read_to_end(&mut data)
        .map_err(|_| TcHostError::Io)?;
    if data.len() > maximum {
        return Err(TcHostError::Invalid);
    }
    Ok(data)
}
pub(super) fn secret(base: &Path, value: &str, maximum: usize) -> Result<String, TcHostError> {
    let data = read(base, value, maximum + 2)?;
    let value = String::from_utf8(data).map_err(|_| TcHostError::Invalid)?;
    let value = value
        .strip_suffix("\r\n")
        .or_else(|| value.strip_suffix('\n'))
        .unwrap_or(&value);
    if value.is_empty() || value.len() > maximum || value.chars().any(char::is_control) {
        return Err(TcHostError::Invalid);
    }
    Ok(value.to_owned())
}
