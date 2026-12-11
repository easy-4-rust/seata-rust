use super::{tc_credential_auth::TcCredentialAuth, tc_principal::TcPrincipal};
use crate::{TcCredential, TcRole, TcServiceError};
/// 显式有界注册授权表，不提供匿名角色或资源通配符。
/// 对应 Java: org.apache.seata.core.auth.AuthValidator 的连接身份验证职责。
#[derive(Clone)]
pub struct TcAccessPolicy {
    credentials: Vec<TcCredential>,
}
fn secret_equal(left: &[u8], right: &[u8]) -> bool {
    let mut difference = left.len() ^ right.len();
    for index in 0..left.len().max(right.len()) {
        difference |= usize::from(
            left.get(index).copied().unwrap_or(0) ^ right.get(index).copied().unwrap_or(0),
        );
    }
    difference == 0
}
impl TcAccessPolicy {
    /// 参数为最多 128 项的显式凭据；返回拒绝重复稳定实例的授权表。
    pub fn new(credentials: Vec<TcCredential>) -> Result<Self, TcServiceError> {
        if credentials.is_empty() || credentials.len() > 128 {
            return Err(TcServiceError::Invalid);
        }
        for (index, credential) in credentials.iter().enumerate() {
            if credentials[..index]
                .iter()
                .any(|other| other.principal.client_id == credential.principal.client_id)
            {
                return Err(TcServiceError::Invalid);
            }
        }
        Ok(Self { credentials })
    }
    /// 参数为原角色/应用/组、有界元数据及同一握手叶证书指纹；返回匹配的受限身份。
    pub(crate) fn authenticate(
        &self,
        role: TcRole,
        application: &str,
        group: &str,
        secret: &str,
        peer_certificate_sha256: Option<&[u8; 32]>,
    ) -> Result<TcPrincipal, TcServiceError> {
        if secret.len() > 1024 {
            return Err(TcServiceError::Denied);
        }
        let mut matched = None;
        for credential in &self.credentials {
            let valid = match &credential.authentication {
                TcCredentialAuth::SharedSecret(expected) => {
                    secret_equal(secret.as_bytes(), expected.as_bytes())
                }
                TcCredentialAuth::PeerCertificate(expected) => {
                    peer_certificate_sha256.is_some_and(|actual| secret_equal(actual, expected))
                }
            };
            if valid
                && credential.principal.accepts_role(role)
                && credential.principal.application_id == application
                && credential.principal.group == group
            {
                if matched.is_some() {
                    return Err(TcServiceError::Denied);
                }
                matched = Some(credential.principal.clone());
            }
        }
        matched.ok_or(TcServiceError::Denied)
    }
}
impl std::fmt::Debug for TcAccessPolicy {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("TcAccessPolicy")
            .field("entries", &self.credentials.len())
            .finish()
    }
}
