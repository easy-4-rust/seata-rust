use super::{reservation::Reservation, retry_task_store::RetryTaskStore};
use crate::{
    recovery::RecoveryGuard, MySqlTransactionStore, RetryPolicy, RetryTask, ScheduledResult,
    StoreCommand, StoreError, TransactionStore,
};
use seata_protocol::GlobalStatus;
use sha2::{Digest, Sha256};

/// 将严格超时的原 Begin 会话 CAS 推进超时回滚，不自行推断分支业务结果。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator#timeoutCheck。
#[derive(Clone)]
pub struct TimeoutManager {
    store: MySqlTransactionStore,
    tasks: RetryTaskStore,
    policy: RetryPolicy,
}
impl TimeoutManager {
    /// 参数为原会话存储和调度预算；返回不自动建表、不启动后台任务的管理器。
    pub fn new(store: MySqlTransactionStore, policy: RetryPolicy) -> Self {
        Self {
            tasks: RetryTaskStore::new(store.clone()),
            store,
            policy,
        }
    }
    /// 参数为受控数据库毫秒时间；返回本批超时决议结果，生产应由数据库时钟调用。
    pub async fn run_once_at(&self, now: i64) -> Result<Vec<ScheduledResult>, StoreError> {
        let mut results = Vec::new();
        for task in self.tasks.due(0, now, self.policy.batch_size).await? {
            let xid = task.xid.clone();
            match RecoveryGuard::acquire(self.store.pool(), &xid).await {
                Ok(Some(mut guard)) => {
                    let result =
                        self.expire(&task, now, &mut guard)
                            .await
                            .unwrap_or_else(|error| ScheduledResult::StoreFailed {
                                xid: xid.clone(),
                                error,
                            });
                    guard.release().await;
                    results.push(result);
                }
                Ok(None) => results.push(ScheduledResult::Busy { xid }),
                Err(error) => results.push(ScheduledResult::StoreFailed { xid, error }),
            }
        }
        Ok(results)
    }
    async fn expire(
        &self,
        task: &RetryTask,
        now: i64,
        guard: &mut RecoveryGuard,
    ) -> Result<ScheduledResult, StoreError> {
        let xid = task.xid.clone();
        match self.tasks.reserve(task, now, self.policy).await? {
            Reservation::Skipped => return Ok(ScheduledResult::Skipped { xid }),
            Reservation::Exhausted => return Ok(ScheduledResult::BudgetExhausted { xid }),
            Reservation::Reserved(_) => {}
        }
        let (global, revision) = self
            .store
            .load_global(&xid)
            .await?
            .ok_or(StoreError::MissingGlobal)?;
        if global.status() != GlobalStatus::Begin
            || i128::from(global.begin_time()) + i128::from(global.timeout()) >= i128::from(now)
        {
            return Ok(ScheduledResult::Skipped { xid });
        }
        guard.check().await?;
        let operation = format!("timeout:{:x}:{revision}", Sha256::digest(xid.as_bytes()));
        let command = StoreCommand::UpdateGlobal {
            session: global.with_status(GlobalStatus::TimeoutRollbacking),
            expected_revision: revision,
        };
        let result = self.store.apply(&operation, command.clone()).await;
        let revision = match result {
            Ok(revision) => revision,
            Err(StoreError::CommitUnknown) => {
                if self
                    .store
                    .receipt(&operation)
                    .await
                    .ok()
                    .flatten()
                    .is_none()
                {
                    return Err(StoreError::CommitUnknown);
                }
                self.store
                    .apply(&operation, command)
                    .await
                    .map_err(|error| match error {
                        StoreError::OperationConflict | StoreError::Corrupt => error,
                        _ => StoreError::CommitUnknown,
                    })?
            }
            Err(error) => return Err(error),
        };
        Ok(ScheduledResult::TimeoutMarked { xid, revision })
    }
}
