use super::tc_host_input::{read, secret};
use crate::TcHostError;
use sqlx::{
    mysql::{MySqlConnectOptions, MySqlSslMode},
    ConnectOptions,
};
use std::{net::IpAddr, path::Path};
/// 独立数据库账号与显式传输策略，不接受含秘密的连接 URL。
/// 对应 Java: DataSource 配置职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostDatabase {
    host: String,
    port: u16,
    database: String,
    user: String,
    password_file: String,
    allow_loopback_plaintext: bool,
    ca_pem_file: Option<String>,
}
impl TcHostDatabase {
    pub(super) fn build(self, base: &Path) -> Result<MySqlConnectOptions, TcHostError> {
        if self.host.is_empty()
            || self.host.len() > 253
            || self.host.chars().any(char::is_control)
            || self.port == 0
            || [&self.database, &self.user]
                .iter()
                .any(|s| s.is_empty() || s.len() > 64 || s.chars().any(char::is_control))
        {
            return Err(TcHostError::Invalid);
        }
        let password = secret(base, &self.password_file, 4096)?;
        let mut options = MySqlConnectOptions::new()
            .host(&self.host)
            .port(self.port)
            .database(&self.database)
            .username(&self.user)
            .password(&password)
            .disable_statement_logging();
        if self.allow_loopback_plaintext {
            if !self.host.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback())
                || self.ca_pem_file.is_some()
            {
                return Err(TcHostError::Invalid);
            }
            options = options.ssl_mode(MySqlSslMode::Disabled);
        } else {
            let ca = read(
                base,
                &self.ca_pem_file.ok_or(TcHostError::Invalid)?,
                1_048_576,
            )?;
            if ca.is_empty() {
                return Err(TcHostError::Invalid);
            }
            options = options
                .ssl_mode(MySqlSslMode::VerifyIdentity)
                .ssl_ca_from_pem(ca);
        }
        Ok(options)
    }
}
