use crate::ChannelRegistryError;
use seata_protocol::BranchType;

/// 原客户端、资源和分支类型共同构成的 RM 路由身份；不解析或改写原客户端文本。
/// 对应 Java: org.apache.seata.core.rpc.netty.ChannelManager 的资源/客户端索引职责。
#[derive(Clone, PartialEq, Eq, Hash)]
pub struct RmChannelKey {
    client_id: String,
    resource_id: String,
    branch_type: BranchType,
}
impl RmChannelKey {
    /// 参数为已由宿主确认的原客户端、资源和类型；返回校验后的不可变路由键。
    pub fn new(
        client_id: String,
        resource_id: String,
        branch_type: BranchType,
    ) -> Result<Self, ChannelRegistryError> {
        if client_id.trim().is_empty()
            || client_id.chars().count() > 64
            || client_id.chars().any(char::is_control)
            || resource_id.trim().is_empty()
            || resource_id.chars().count() > 256
            || resource_id.chars().any(char::is_control)
        {
            return Err(ChannelRegistryError::Invalid);
        }
        Ok(Self {
            client_id,
            resource_id,
            branch_type,
        })
    }
    /// 无参数；返回原客户端身份。
    pub fn client_id(&self) -> &str {
        &self.client_id
    }
    /// 无参数；返回原资源文本。
    pub fn resource_id(&self) -> &str {
        &self.resource_id
    }
    /// 无参数；返回原分支类型。
    pub fn branch_type(&self) -> BranchType {
        self.branch_type
    }
}
impl std::fmt::Debug for RmChannelKey {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RmChannelKey")
            .field("branch_type", &self.branch_type)
            .finish_non_exhaustive()
    }
}
