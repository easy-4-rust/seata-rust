use crate::{BranchCallError, BranchSession, RecoveryDirection};
use seata_protocol::BranchStatus;
use std::future::Future;

/// 使用原分支身份执行一次有界二阶段调用；不承担自动重试或方向选择。
/// 对应 Java: org.apache.seata.server.coordinator.AbstractCore 的分支远程调用职责。
pub trait BranchInvoker: Send + Sync {
    /// 参数为持久原分支及已决议方向；返回经过响应前缀和身份校验的分支状态。
    fn invoke(
        &self,
        branch: &BranchSession,
        direction: RecoveryDirection,
    ) -> impl Future<Output = Result<BranchStatus, BranchCallError>> + Send;
}
