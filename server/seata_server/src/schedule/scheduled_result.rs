use crate::{RecoveryError, RecoveryOutcome, StoreError};

/// 一个原 XID 的调度结果，返回身份供调用者关联；Debug 不回显身份。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator 的调度结果职责。
#[derive(Clone, PartialEq, Eq)]
pub enum ScheduledResult {
    /// 超时回滚决议已持久化。
    TimeoutMarked {
        /// 原 XID。
        xid: String,
        /// 新全局版本。
        revision: u64,
    },
    /// 二阶段恢复已返回其持久结果。
    Recovered {
        /// 原 XID。
        xid: String,
        /// 原恢复结果。
        outcome: RecoveryOutcome,
    },
    /// 原 XID 正被其他恢复器占用，未消费尝试。
    Busy {
        /// 原 XID。
        xid: String,
    },
    /// 当前任务已变化或尚未满足条件。
    Skipped {
        /// 原 XID。
        xid: String,
    },
    /// 调度预算耗尽，业务状态与锁保留。
    BudgetExhausted {
        /// 原 XID。
        xid: String,
    },
    /// 存储操作失败，不推断业务未执行。
    StoreFailed {
        /// 原 XID。
        xid: String,
        /// 原静态存储错误。
        error: StoreError,
    },
    /// 恢复失败，原状态保留。
    RecoveryFailed {
        /// 原 XID。
        xid: String,
        /// 原恢复错误。
        error: RecoveryError,
    },
}
impl ScheduledResult {
    /// 无参数；返回原全局身份，不从结果类别推断全局成功。
    pub fn xid(&self) -> &str {
        match self {
            Self::TimeoutMarked { xid, .. }
            | Self::Recovered { xid, .. }
            | Self::Busy { xid }
            | Self::Skipped { xid }
            | Self::BudgetExhausted { xid }
            | Self::StoreFailed { xid, .. }
            | Self::RecoveryFailed { xid, .. } => xid,
        }
    }
}
impl std::fmt::Debug for ScheduledResult {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let kind = match self {
            Self::TimeoutMarked { .. } => "timeout_marked",
            Self::Recovered { .. } => "recovered",
            Self::Busy { .. } => "busy",
            Self::Skipped { .. } => "skipped",
            Self::BudgetExhausted { .. } => "budget_exhausted",
            Self::StoreFailed { .. } => "store_failed",
            Self::RecoveryFailed { .. } => "recovery_failed",
        };
        f.debug_struct("ScheduledResult")
            .field("kind", &kind)
            .finish_non_exhaustive()
    }
}
