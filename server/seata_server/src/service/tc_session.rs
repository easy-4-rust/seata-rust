use super::tc_principal::TcPrincipal;
use crate::{RmChannelKey, RmChannelRegistry};
use seata_transport::{ConnectionGeneration, ResourceKey};
use std::collections::HashSet;
/// 单个原代际的注册身份、已发布资源和有限请求历史；Drop 只清理自己的路由。
/// 对应 Java: org.apache.seata.core.rpc.RpcContext 的通道会话职责。
pub(crate) struct TcSession {
    pub(crate) principal: Option<TcPrincipal>,
    pub(crate) tm_registered: bool,
    pub(crate) peer_certificate_sha256: Option<[u8; 32]>,
    pub(crate) resources: HashSet<ResourceKey>,
    pub(crate) requests: HashSet<i32>,
    pub(crate) connection_id: i64,
    pub(crate) generation: ConnectionGeneration,
    pub(crate) channels: RmChannelRegistry,
}
impl TcSession {
    /// 无参数；返回当前已激活权限的请求视图，原完整授权身份保持不变。
    pub(crate) fn request_principal(&self) -> Option<TcPrincipal> {
        self.principal.as_ref().map(|principal| {
            let mut active = principal.clone();
            // 主角色 RM 的附加 TM 权限必须由 TM 注册激活；RM 资源另受登记集合约束。
            active.allow_tm &= self.tm_registered;
            active
        })
    }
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
