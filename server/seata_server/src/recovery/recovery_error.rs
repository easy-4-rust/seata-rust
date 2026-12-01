use crate::StoreError;

/// 持久恢复的存储/状态边界；出站未知不会被转成成功。
/// 对应 Java: org.apache.seata.core.exception.TransactionException 的协调器恢复职责。
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum RecoveryError {
    /// 元数据操作失败；原提交不确定性保持原样。
    #[error(transparent)]
    Store(#[from] StoreError),
    /// 当前分支状态与全局方向冲突，保留现场人工核对。
    #[error("coordinator recovery state conflict")]
    InvalidState,
    /// Saga 尚未具备本引擎的恢复实现。
    #[error("coordinator recovery branch type unsupported")]
    UnsupportedBranchType,
}
