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
    #[serde(default)]
    allow_tm: bool,
    secret_file: Option<String>,
    auth_mode: Option<String>,
    peer_certificate_sha256: Option<String>,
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
        let resources = self
            .resources
            .into_iter()
            .map(TcHostResource::build)
            .collect::<Result<Vec<_>, _>>()?;
        let credential = match (
            self.auth_mode.as_deref(),
            self.secret_file,
            self.peer_certificate_sha256,
        ) {
            (None | Some("shared_secret"), Some(path), None) => TcCredential::new(
                self.application_id,
                self.group,
                self.client_id,
                role,
                secret(base, &path, 1024)?,
                resources,
            ),
            (Some("peer_certificate"), None, Some(pin)) => {
                if pin.len() != 64 || !pin.is_ascii() {
                    return Err(TcHostError::Invalid);
                }
                let mut digest = [0; 32];
                for (index, byte) in digest.iter_mut().enumerate() {
                    *byte = u8::from_str_radix(&pin[index * 2..index * 2 + 2], 16)
                        .map_err(|_| TcHostError::Invalid)?;
                }
                TcCredential::for_certificate(
                    self.application_id,
                    self.group,
                    self.client_id,
                    role,
                    digest,
                    resources,
                )
            }
            _ => return Err(TcHostError::Invalid),
        };
        let credential = credential.map_err(|_| TcHostError::Invalid)?;
        if self.allow_tm {
            credential.with_tm_role().map_err(|_| TcHostError::Invalid)
        } else {
            Ok(credential)
        }
    }
}
