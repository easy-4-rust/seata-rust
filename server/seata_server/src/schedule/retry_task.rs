use crate::{session::transaction_id, StoreError};
use sqlx::{mysql::MySqlRow, Row};

/// 原 XID 的持久调度状态；任务身份不代替分支业务身份。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator 的待重试会话职责。
#[derive(Clone, PartialEq, Eq)]
pub struct RetryTask {
    pub(crate) xid: String,
    pub(crate) kind: u8,
    pub(crate) state: u8,
    pub(crate) attempts: u32,
    pub(crate) next_attempt_ms: i64,
    pub(crate) revision: u64,
}
impl RetryTask {
    /// 无参数；返回原全局 XID。
    pub fn xid(&self) -> &str {
        &self.xid
    }
    /// 无参数；返回已经持久预留的调度尝试次数。
    pub fn attempts(&self) -> u32 {
        self.attempts
    }
    /// 无参数；返回数据库毫秒时钟域内的下一次可执行时间。
    pub fn next_attempt_ms(&self) -> i64 {
        self.next_attempt_ms
    }
    /// 无参数；返回最近一次与此任务同事务提交的全局版本。
    pub fn revision(&self) -> u64 {
        self.revision
    }
    /// 无参数；返回是否为 Begin 的超时决议任务。
    pub fn is_timeout(&self) -> bool {
        self.kind == 0
    }
    /// 无参数；返回是否被停止/预算挂起，不推断业务失败。
    pub fn is_suspended(&self) -> bool {
        self.state == 1
    }
    /// 无参数；返回是否已随全局终态关闭。
    pub fn is_finished(&self) -> bool {
        self.state == 2
    }
    /// 参数为固定自有表行；返回已校验身份、范围和版本的任务。
    pub(crate) fn decode(row: MySqlRow) -> Result<Self, StoreError> {
        let xid: Vec<u8> = row.try_get("xid").map_err(|_| StoreError::Corrupt)?;
        let task = Self {
            xid: String::from_utf8(xid).map_err(|_| StoreError::Corrupt)?,
            kind: row.try_get("kind").map_err(|_| StoreError::Corrupt)?,
            state: row.try_get("state").map_err(|_| StoreError::Corrupt)?,
            attempts: row.try_get("attempts").map_err(|_| StoreError::Corrupt)?,
            next_attempt_ms: row
                .try_get("next_attempt_ms")
                .map_err(|_| StoreError::Corrupt)?,
            revision: row
                .try_get("last_revision")
                .map_err(|_| StoreError::Corrupt)?,
        };
        if task.kind > 1
            || task.state > 2
            || task.next_attempt_ms < 0
            || task.revision == 0
            || transaction_id(&task.xid).is_err()
        {
            return Err(StoreError::Corrupt);
        }
        Ok(task)
    }
}
impl std::fmt::Debug for RetryTask {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RetryTask")
            .field("kind", &self.kind)
            .field("state", &self.state)
            .field("attempts", &self.attempts)
            .field("next_attempt_ms", &self.next_attempt_ms)
            .field("revision", &self.revision)
            .finish_non_exhaustive()
    }
}
