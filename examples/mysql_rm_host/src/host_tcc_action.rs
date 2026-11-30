use crate::HostError;
use seata_tcc::TccBusinessAction;
use seata_transport::ResourceKey;
use std::{fmt, sync::Arc};

/// 应用提供的真实 TCC 业务绑定，名字和动态上下文要求在启动前固定。
/// 对应 Java: org.apache.seata.rm.tcc.TCCResource；Rust 宿主的拥有式业务绑定扩展。
pub struct HostTccAction {
    pub(crate) name: String,
    pub(crate) action: Arc<dyn TccBusinessAction>,
    pub(crate) context_reporting: bool,
}
impl HostTccAction {
    /// 参数为精确动作名和真实三阶段实现；返回有界且可完整广告的绑定，不执行业务。
    pub fn new(name: String, action: Arc<dyn TccBusinessAction>) -> Result<Self, HostError> {
        if name.len() > 512
            || ResourceKey::new(seata_protocol::BranchType::Tcc, name.clone()).is_err()
        {
            return Err(HostError::config("tcc_action_name"));
        }
        Ok(Self {
            name,
            action,
            context_reporting: false,
        })
    }
    /// 消耗原绑定；显式启用原 020 上下文协议，启动及健康检查同时要求该表。
    pub fn with_context_reporting(mut self) -> Self {
        self.context_reporting = true;
        self
    }
}
impl fmt::Debug for HostTccAction {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("HostTccAction")
            .field("action_name_bytes", &self.name.len())
            .field("context_reporting", &self.context_reporting)
            .finish_non_exhaustive()
    }
}
