use super::{tc_credential_auth::TcCredentialAuth, tc_principal::TcPrincipal};
use crate::{TcRole, TcServiceError};
use seata_transport::ResourceKey;
/// 首期显式注册凭据和稳定实例授权；Debug 不输出秘密或应用/资源。
/// 对应 Java: org.apache.seata.core.auth.AuthValidator 的注册授权职责。
#[derive(Clone)]
pub struct TcCredential {
    pub(crate) principal: TcPrincipal,
    pub(super) authentication: TcCredentialAuth,
}
impl TcCredential {
    /// 无参数；仅为已有精确资源的 RM 凭据追加 TM 授权，返回同一稳定实例的共享凭据。
    /// TM 凭据调用返回 Invalid；追加授权不代替同一连接上的实际 TM/RM 注册。
    pub fn with_tm_role(mut self) -> Result<Self, TcServiceError> {
        if self.principal.role != TcRole::Rm {
            return Err(TcServiceError::Invalid);
        }
        self.principal.allow_tm = true;
        Ok(self)
    }
    /// 参数为应用、组、稳定实例、角色、注册秘密和精确资源清单；返回校验后的授权项。
    pub fn new(
        application_id: String,
        group: String,
        client_id: String,
        role: TcRole,
        secret: String,
        resources: Vec<ResourceKey>,
    ) -> Result<Self, TcServiceError> {
        if !(16..=1024).contains(&secret.len()) || secret.chars().any(char::is_control) {
            return Err(TcServiceError::Invalid);
        }
        Ok(Self {
            principal: Self::principal(application_id, group, client_id, role, resources)?,
            authentication: TcCredentialAuth::SharedSecret(secret),
        })
    }
    /// 参数为原应用/组/稳定实例/角色、已批准客户端叶证书 DER 的 SHA-256 及资源；返回只接受该 mTLS 证书的授权项。
    /// 注册元数据不构成证明；明文连接和其他受信证书不能替代原指纹。
    pub fn for_certificate(
        application_id: String,
        group: String,
        client_id: String,
        role: TcRole,
        peer_certificate_sha256: [u8; 32],
        resources: Vec<ResourceKey>,
    ) -> Result<Self, TcServiceError> {
        if peer_certificate_sha256 == [0; 32] {
            return Err(TcServiceError::Invalid);
        }
        Ok(Self {
            principal: Self::principal(application_id, group, client_id, role, resources)?,
            authentication: TcCredentialAuth::PeerCertificate(peer_certificate_sha256),
        })
    }
    fn principal(
        application_id: String,
        group: String,
        client_id: String,
        role: TcRole,
        resources: Vec<ResourceKey>,
    ) -> Result<TcPrincipal, TcServiceError> {
        if [&application_id, &group, &client_id]
            .iter()
            .any(|value| value.trim().is_empty() || value.chars().any(char::is_control))
            || application_id.chars().count() > 32
            || group.chars().count() > 32
            || client_id.chars().count() > 64
            || resources.len() > 64
            || (role == TcRole::Tm && !resources.is_empty())
            || (role == TcRole::Rm && resources.is_empty())
            || resources
                .iter()
                .any(|resource| resource.resource_id().chars().count() > 256)
        {
            return Err(TcServiceError::Invalid);
        }
        Ok(TcPrincipal {
            application_id,
            group,
            client_id,
            role,
            allow_tm: false,
            resources,
        })
    }
}
impl std::fmt::Debug for TcCredential {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("TcCredential")
            .field("role", &self.principal.role)
            .field("allow_tm", &self.principal.allow_tm)
            .finish_non_exhaustive()
    }
}
