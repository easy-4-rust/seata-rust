use super::reservation::Reservation;
use crate::{MySqlTransactionStore, RetryPolicy, RetryTask, StoreCommand, StoreError};
use seata_protocol::GlobalStatus;
use sqlx::{MySql, Transaction};
use std::time::Duration;

const TASK: &str =
    "SELECT xid,kind,state,attempts,next_attempt_ms,last_revision FROM seata_rs_tc_retry_v1";

/// 自有调度表与原会话版本之间的持久边界，构造不执行 DDL。
/// 对应 Java: org.apache.seata.server.session.SessionHolder 的待调度会话管理职责。
#[derive(Clone)]
pub(crate) struct RetryTaskStore {
    store: MySqlTransactionStore,
}
impl RetryTaskStore {
    /// 参数为原会话存储；返回使用相同数据库配置的任务存储。
    pub(crate) fn new(store: MySqlTransactionStore) -> Self {
        Self { store }
    }

    /// 参数为原事务、元数据命令和新版本；任务与原会话/回执同提交，禁止清空同阶段预算。
    pub(crate) async fn sync(
        tx: &mut Transaction<'_, MySql>,
        command: &StoreCommand,
        revision: u64,
    ) -> Result<(), StoreError> {
        match command {
            StoreCommand::CreateGlobal(session) | StoreCommand::UpdateGlobal { session, .. } => {
                let status = session.status();
                let kind = match status {
                    GlobalStatus::Begin => Some(0u8),
                    GlobalStatus::Committing
                    | GlobalStatus::CommitRetrying
                    | GlobalStatus::AsyncCommitting
                    | GlobalStatus::Rollbacking
                    | GlobalStatus::RollbackRetrying
                    | GlobalStatus::TimeoutRollbacking
                    | GlobalStatus::TimeoutRollbackRetrying => Some(1u8),
                    _ => None,
                };
                if let Some(kind) = kind {
                    let due = if kind == 0 {
                        session
                            .begin_time()
                            .saturating_add(i64::from(session.timeout()))
                            .saturating_add(1)
                    } else {
                        0
                    };
                    sqlx::query("INSERT INTO seata_rs_tc_retry_v1(xid,kind,state,attempts,next_attempt_ms,last_revision) VALUES(?,?,0,0,?,?) ON DUPLICATE KEY UPDATE next_attempt_ms=IF(kind<>?,?,next_attempt_ms),attempts=IF(kind<>?,0,attempts),state=IF(kind<>?,0,state),kind=?,last_revision=?")
                        .bind(session.xid().as_bytes()).bind(kind).bind(due).bind(revision).bind(kind).bind(due).bind(kind).bind(kind).bind(kind).bind(revision).execute(&mut **tx).await.map_err(|_|StoreError::Database)?;
                } else {
                    let state = if matches!(
                        status,
                        GlobalStatus::Unknown
                            | GlobalStatus::CommitRetryTimeout
                            | GlobalStatus::RollbackRetryTimeout
                            | GlobalStatus::Deleting
                            | GlobalStatus::StopCommitOrCommitRetry
                            | GlobalStatus::StopRollbackOrRollbackRetry
                    ) {
                        1u8
                    } else {
                        2u8
                    };
                    sqlx::query(
                        "UPDATE seata_rs_tc_retry_v1 SET state=?,last_revision=? WHERE xid=?",
                    )
                    .bind(state)
                    .bind(revision)
                    .bind(session.xid().as_bytes())
                    .execute(&mut **tx)
                    .await
                    .map_err(|_| StoreError::Database)?;
                }
            }
            StoreCommand::RemoveGlobal { xid, .. } => {
                sqlx::query("UPDATE seata_rs_tc_retry_v1 SET state=2,last_revision=? WHERE xid=?")
                    .bind(revision)
                    .bind(xid.as_bytes())
                    .execute(&mut **tx)
                    .await
                    .map_err(|_| StoreError::Database)?;
            }
            _ => {
                sqlx::query("UPDATE seata_rs_tc_retry_v1 SET last_revision=? WHERE xid=?")
                    .bind(revision)
                    .bind(command.xid().as_bytes())
                    .execute(&mut **tx)
                    .await
                    .map_err(|_| StoreError::Database)?;
            }
        }
        Ok(())
    }

    /// 参数为原 XID；返回完整有界调度状态，不从缺失记录推断业务结果。
    pub(crate) async fn task(&self, xid: &str) -> Result<Option<RetryTask>, StoreError> {
        crate::session::transaction_id(xid)?;
        let row = tokio::time::timeout(
            Duration::from_secs(10),
            sqlx::query(&format!("{TASK} WHERE xid=?"))
                .bind(xid.as_bytes())
                .fetch_optional(self.store.pool()),
        )
        .await
        .map_err(|_| StoreError::Database)?
        .map_err(|_| StoreError::Database)?;
        row.map(RetryTask::decode).transpose()
    }
    /// 参数为任务类型、原数据库毫秒时间和最大批次；返回到期且未挂起的有界候选。
    pub(crate) async fn due(
        &self,
        kind: u8,
        now: i64,
        limit: u32,
    ) -> Result<Vec<RetryTask>, StoreError> {
        if kind > 1 || now < 0 || !(1..=1024).contains(&limit) {
            return Err(StoreError::Invalid);
        }
        let rows=tokio::time::timeout(Duration::from_secs(10),sqlx::query(&format!("{TASK} WHERE kind=? AND state=0 AND next_attempt_ms<=? ORDER BY next_attempt_ms,xid LIMIT ?")).bind(kind).bind(now).bind(limit).fetch_all(self.store.pool())).await.map_err(|_|StoreError::Database)?.map_err(|_|StoreError::Database)?;
        rows.into_iter().map(RetryTask::decode).collect()
    }
    /// 无参数；返回数据库的当前毫秒时钟，失败不回退到猜测时间。
    pub(crate) async fn now_ms(&self) -> Result<i64, StoreError> {
        let now: i64 = tokio::time::timeout(
            Duration::from_secs(10),
            sqlx::query_scalar("SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS SIGNED)")
                .fetch_one(self.store.pool()),
        )
        .await
        .map_err(|_| StoreError::Database)?
        .map_err(|_| StoreError::Database)?;
        if now < 0 {
            return Err(StoreError::Corrupt);
        }
        Ok(now)
    }
    /// 参数为原候选、时钟和预算；成功预留持久尝试，未知 COMMIT 时禁止调用 RM。
    pub(crate) async fn reserve(
        &self,
        task: &RetryTask,
        now: i64,
        policy: RetryPolicy,
    ) -> Result<Reservation, StoreError> {
        let mut committing = false;
        tokio::time::timeout(
            Duration::from_secs(20),
            self.reserve_inner(task, now, policy, &mut committing),
        )
        .await
        .unwrap_or(Err(if committing {
            StoreError::CommitUnknown
        } else {
            StoreError::Database
        }))
    }
    async fn reserve_inner(
        &self,
        task: &RetryTask,
        now: i64,
        policy: RetryPolicy,
        committing: &mut bool,
    ) -> Result<Reservation, StoreError> {
        let mut tx = self
            .store
            .pool()
            .begin()
            .await
            .map_err(|_| StoreError::Database)?;
        // 与会话写入保持相同锁顺序：先版本行，再调度行。
        let revision: Option<u64> = sqlx::query_scalar(
            "SELECT revision FROM seata_rs_tc_revision_v1 WHERE xid=? FOR UPDATE",
        )
        .bind(task.xid.as_bytes())
        .fetch_optional(&mut *tx)
        .await
        .map_err(|_| StoreError::Database)?;
        let row = sqlx::query(&format!("{TASK} WHERE xid=? FOR UPDATE"))
            .bind(task.xid.as_bytes())
            .fetch_optional(&mut *tx)
            .await
            .map_err(|_| StoreError::Database)?;
        let Some(row) = row else {
            return Ok(Reservation::Skipped);
        };
        let mut current = RetryTask::decode(row)?;
        if revision != Some(current.revision) {
            return Err(StoreError::Corrupt);
        }
        if current.kind != task.kind || current.state != 0 || current.next_attempt_ms > now {
            return Ok(Reservation::Skipped);
        }
        let exhausted = current.attempts >= policy.maximum_attempts;
        if exhausted {
            sqlx::query("UPDATE seata_rs_tc_retry_v1 SET state=1 WHERE xid=?")
                .bind(task.xid.as_bytes())
                .execute(&mut *tx)
                .await
                .map_err(|_| StoreError::Database)?;
        } else {
            current.attempts += 1;
            current.next_attempt_ms = now.saturating_add(policy.delay_ms(current.attempts)? as i64);
            sqlx::query("UPDATE seata_rs_tc_retry_v1 SET attempts=?,next_attempt_ms=? WHERE xid=?")
                .bind(current.attempts)
                .bind(current.next_attempt_ms)
                .bind(task.xid.as_bytes())
                .execute(&mut *tx)
                .await
                .map_err(|_| StoreError::Database)?;
        }
        *committing = true;
        tx.commit().await.map_err(|_| StoreError::CommitUnknown)?;
        Ok(if exhausted {
            Reservation::Exhausted
        } else {
            Reservation::Reserved(current)
        })
    }
    /// 参数为原预留；只挂起仍属于这次尝试的活动任务，不覆盖并发终态或新阶段。
    pub(crate) async fn suspend(&self, task: &RetryTask) -> Result<(), StoreError> {
        tokio::time::timeout(Duration::from_secs(10),sqlx::query("UPDATE seata_rs_tc_retry_v1 SET state=1 WHERE xid=? AND kind=? AND state=0 AND attempts=? AND next_attempt_ms=?").bind(task.xid.as_bytes()).bind(task.kind).bind(task.attempts).bind(task.next_attempt_ms).execute(self.store.pool())).await.map_err(|_|StoreError::CommitUnknown)?.map_err(|_|StoreError::CommitUnknown)?;
        Ok(())
    }
}
