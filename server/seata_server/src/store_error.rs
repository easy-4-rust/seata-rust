/// 会话存储的明确拒绝、损坏和提交不确定性；不回显 SQL、载荷或连接凭据。
/// 对应 Java: org.apache.seata.core.exception.TransactionException 的持久化错误职责。
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum StoreError {
    /// 输入不满足会话或存储边界。
    #[error("invalid coordinator store input")]
    Invalid,
    /// 尚未发送 COMMIT 的数据库操作不可用。
    #[error("coordinator database unavailable before commit")]
    Database,
    /// 原操作可能已经持久化；必须查询原操作凭据，不得盲目重放业务。
    #[error("coordinator commit outcome unknown; reconcile original operation")]
    CommitUnknown,
    /// 期望版本已过期或 XID 已被使用。
    #[error("coordinator session revision conflict")]
    RevisionConflict,
    /// 同一操作标识被用于不同命令。
    #[error("coordinator operation identity conflict")]
    OperationConflict,
    /// 分支或全局的不可变身份不一致。
    #[error("coordinator session identity conflict")]
    IdentityConflict,
    /// 原资源的行锁已被其他全局事务持有；本次登记未提交。
    #[error("coordinator global row lock conflict")]
    LockConflict,
    /// 全局已进入二阶段，不能登记新的分支。
    #[error("coordinator phase does not allow new participants")]
    PhaseConflict,
    /// 不存在仍受管理的父全局会话。
    #[error("coordinator global session missing")]
    MissingGlobal,
    /// 删除全局前仍有分支。
    #[error("coordinator global session still owns branches")]
    BranchesRemain,
    /// 持久载荷损坏、超限或索引不一致。
    #[error("coordinator session data corrupt")]
    Corrupt,
}
