use super::tc_principal::TcPrincipal;
use crate::{TcRole, TcServiceError};
use seata_transport::ResourceKey;
/// 首期显式注册凭据和稳定实例授权；Debug 不输出秘密或应用/资源。
/// 对应 Java: org.apache.seata.core.auth.AuthValidator 的注册授权职责。
#[derive(Clone)]
pub struct TcCredential {
    pub(crate) principal: TcPrincipal,
    pub(crate) secret: String,
}
impl TcCredential {
    /// 参数为应用、组、稳定实例、角色、注册秘密和精确资源清单；返回校验后的授权项。
    pub fn new(
        application_id: String,
        group: String,
        client_id: String,
        role: TcRole,
        secret: String,
        resources: Vec<ResourceKey>,
    ) -> Result<Self, TcServiceError> {
        if [&application_id, &group, &client_id]
            .iter()
            .any(|value| value.trim().is_empty() || value.chars().any(char::is_control))
            || application_id.chars().count() > 32
            || group.chars().count() > 32
            || client_id.chars().count() > 64
            || !(16..=1024).contains(&secret.len())
            || secret.chars().any(char::is_control)
            || resources.len() > 64
            || (role == TcRole::Tm && !resources.is_empty())
            || (role == TcRole::Rm && resources.is_empty())
            || resources
                .iter()
                .any(|resource| resource.resource_id().chars().count() > 256)
        {
            return Err(TcServiceError::Invalid);
        }
        Ok(Self {
            principal: TcPrincipal {
                application_id,
                group,
                client_id,
                role,
                resources,
            },
            secret,
        })
    }
}
impl std::fmt::Debug for TcCredential {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("TcCredential")
            .field("role", &self.principal.role)
            .finish_non_exhaustive()
    }
}
