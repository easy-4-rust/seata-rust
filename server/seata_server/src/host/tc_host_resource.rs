use crate::TcHostError;
use seata_protocol::BranchType;
use seata_transport::ResourceKey;
/// 精确资源授权配置；不提供通配符或模式自动回退。
/// 对应 Java: ChannelManager 资源路由职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostResource {
    branch_type: String,
    resource_id: String,
}
impl TcHostResource {
    pub(super) fn build(self) -> Result<ResourceKey, TcHostError> {
        let kind = match self.branch_type.as_str() {
            "at" => BranchType::At,
            "tcc" => BranchType::Tcc,
            "xa" => BranchType::Xa,
            _ => return Err(TcHostError::Invalid),
        };
        ResourceKey::new(kind, self.resource_id).map_err(|_| TcHostError::Invalid)
    }
}
