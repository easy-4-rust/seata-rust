use super::{tc_host_input::secret, tc_host_resource::TcHostResource};
use crate::{TcCredential, TcHostError, TcRole};
use std::path::Path;
/// 单个应用稳定实例的秘密文件及精确授权配置。
/// 对应 Java: AuthValidator 注册配置职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostCredential {
    application_id: String,
    group: String,
    client_id: String,
    role: String,
    secret_file: String,
    resources: Vec<TcHostResource>,
}
impl TcHostCredential {
    pub(super) fn build(self, base: &Path) -> Result<TcCredential, TcHostError> {
        if self.resources.len() > 64 {
            return Err(TcHostError::Invalid);
        }
        let role = match self.role.as_str() {
            "tm" => TcRole::Tm,
            "rm" => TcRole::Rm,
            _ => return Err(TcHostError::Invalid),
        };
        TcCredential::new(
            self.application_id,
            self.group,
            self.client_id,
            role,
            secret(base, &self.secret_file, 1024)?,
            self.resources
                .into_iter()
                .map(TcHostResource::build)
                .collect::<Result<Vec<_>, _>>()?,
        )
        .map_err(|_| TcHostError::Invalid)
    }
}
