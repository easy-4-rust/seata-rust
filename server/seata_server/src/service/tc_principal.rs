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
    pub(crate) resources: Vec<ResourceKey>,
}
