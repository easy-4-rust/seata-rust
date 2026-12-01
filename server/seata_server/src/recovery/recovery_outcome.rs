use seata_protocol::GlobalStatus;

/// 单个原全局会话的持久恢复结果，不代替 TM 原响应。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCore 的恢复结果职责。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RecoveryOutcome {
    /// 全局尚未决议、已终结或被运维停止，没有发送二阶段。
    Idle(GlobalStatus),
    /// 另一连接正在恢复同一数据库的同一 XID。
    Busy,
    /// 已持久全局终态，所有分支和其锁声明已清理。
    Completed(GlobalStatus),
    /// 原分支和锁保留，持久状态要求后续重试。
    Retrying(GlobalStatus),
    /// 不可重试失败已持久化，保留原分支/锁供运维处理。
    Failed(GlobalStatus),
    /// 分支明确 STOP_RETRY，保留原现场且不自动出站。
    Stopped(GlobalStatus),
}
