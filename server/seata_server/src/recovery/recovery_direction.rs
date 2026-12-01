/// 已由全局持久状态决议的二阶段方向，不从调用错误推断相反决议。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCore 的二阶段方向职责。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RecoveryDirection {
    /// 原全局已决议提交。
    Commit,
    /// 原全局已决议回滚（包括超时回滚）。
    Rollback,
}
