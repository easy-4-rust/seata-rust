use super::tc_principal::TcPrincipal;
use crate::{RmChannelKey, RmChannelRegistry};
use seata_transport::{ConnectionGeneration, ResourceKey};
use std::collections::HashSet;
/// 单个原代际的注册身份、已发布资源和有限请求历史；Drop 只清理自己的路由。
/// 对应 Java: org.apache.seata.core.rpc.RpcContext 的通道会话职责。
pub(crate) struct TcSession {
    pub(crate) principal: Option<TcPrincipal>,
    pub(crate) peer_certificate_sha256: Option<[u8; 32]>,
    pub(crate) resources: HashSet<ResourceKey>,
    pub(crate) requests: HashSet<i32>,
    pub(crate) connection_id: i64,
    pub(crate) generation: ConnectionGeneration,
    pub(crate) channels: RmChannelRegistry,
}
impl Drop for TcSession {
    fn drop(&mut self) {
        if let Some(principal) = &self.principal {
            for resource in &self.resources {
                if let Ok(key) = RmChannelKey::new(
                    principal.client_id.clone(),
                    resource.resource_id().into(),
                    resource.branch_type(),
                ) {
                    let _ = self.channels.remove(&key, self.generation);
                }
            }
        }
    }
}
