use crate::TcRole;
use seata_transport::ResourceKey;
/// 经注册凭据校验产生的连接身份，不提供外部构造入口。
/// 对应 Java: org.apache.seata.core.rpc.RpcContext 的应用/组/客户端身份职责。
#[derive(Clone, PartialEq, Eq)]
pub(crate) struct TcPrincipal {
    pub(crate) application_id: String,
    pub(crate) group: String,
    pub(crate) client_id: String,
    pub(crate) role: TcRole,
    pub(crate) allow_tm: bool,
    pub(crate) resources: Vec<ResourceKey>,
}
impl TcPrincipal {
    /// 参数为请求的角色；返回完整或已激活身份视图是否允许该角色。
    pub(crate) fn accepts_role(&self, role: TcRole) -> bool {
        self.role == role || (role == TcRole::Tm && self.allow_tm)
    }
}
