use super::{reservation::Reservation, retry_task_store::RetryTaskStore};
use crate::{
    recovery::RecoveryGuard, BranchInvoker, MySqlTransactionStore, RecoveryEngine, RecoveryError,
    RecoveryOutcome, RetryPolicy, RetryTask, ScheduledResult, StoreError, TimeoutManager,
};
use std::{sync::Arc, time::Duration};
use tokio::{sync::watch, task::JoinSet};

/// 有界调度原数据库中的超时/恢复任务，持久预算先于任何出站调用。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator 的 retry/timeout 周期调度职责。
pub struct RetryScheduler<I> {
    store: MySqlTransactionStore,
    tasks: RetryTaskStore,
    engine: Arc<RecoveryEngine<I>>,
    timeouts: TimeoutManager,
    policy: RetryPolicy,
}
impl<I: BranchInvoker + 'static> RetryScheduler<I> {
    /// 参数为原存储、原身份调用器、持久调度预算和单次出站期限；返回未启动的调度器。
    pub fn new(
        store: MySqlTransactionStore,
        invoker: I,
        policy: RetryPolicy,
        call_timeout: Duration,
    ) -> Result<Self, StoreError> {
        Ok(Self {
            tasks: RetryTaskStore::new(store.clone()),
            engine: Arc::new(RecoveryEngine::new(store.clone(), invoker, call_timeout)?),
            timeouts: TimeoutManager::new(store.clone(), policy),
            store,
            policy,
        })
    }
    /// 参数为原 XID；返回原持久任务状态，缺失不表示全局不存在。
    pub async fn task(&self, xid: &str) -> Result<Option<RetryTask>, StoreError> {
        self.tasks.task(xid).await
    }
    /// 无参数；读取数据库时钟并执行一个有界批次，返回逐 XID 结果。
    pub async fn run_once(&self) -> Result<Vec<ScheduledResult>, StoreError> {
        self.run_once_at(self.tasks.now_ms().await?).await
    }
    /// 参数为受控数据库毫秒时间；先处理到期 Begin，再恢复有界到期二阶段任务。
    pub async fn run_once_at(&self, now: i64) -> Result<Vec<ScheduledResult>, StoreError> {
        let mut results = self.timeouts.run_once_at(now).await?;
        let mut workers = JoinSet::new();
        for task in self.tasks.due(1, now, self.policy.batch_size).await? {
            while workers.len() >= self.policy.concurrent {
                results.push(
                    workers
                        .join_next()
                        .await
                        .ok_or(StoreError::Database)?
                        .map_err(|_| StoreError::Database)?,
                );
            }
            let store = self.store.clone();
            let tasks = self.tasks.clone();
            let engine = self.engine.clone();
            let policy = self.policy;
            workers.spawn(async move {
                let xid = task.xid.clone();
                match RecoveryGuard::acquire(store.pool(), &xid).await {
                    Ok(Some(mut guard)) => {
                        let result =
                            Self::recover_task(&tasks, &engine, policy, &task, now, &mut guard)
                                .await;
                        guard.release().await;
                        result
                    }
                    Ok(None) => ScheduledResult::Busy { xid },
                    Err(error) => ScheduledResult::StoreFailed { xid, error },
                }
            });
        }
        while let Some(result) = workers.join_next().await {
            results.push(result.map_err(|_| StoreError::Database)?);
        }
        results.sort_by(|left, right| left.xid().cmp(right.xid()));
        Ok(results)
    }
    async fn recover_task(
        tasks: &RetryTaskStore,
        engine: &RecoveryEngine<I>,
        policy: RetryPolicy,
        task: &RetryTask,
        now: i64,
        guard: &mut RecoveryGuard,
    ) -> ScheduledResult {
        let xid = task.xid.clone();
        let reserved = match tasks.reserve(task, now, policy).await {
            Ok(Reservation::Reserved(task)) => task,
            Ok(Reservation::Exhausted) => return ScheduledResult::BudgetExhausted { xid },
            Ok(Reservation::Skipped) => return ScheduledResult::Skipped { xid },
            Err(error) => return ScheduledResult::StoreFailed { xid, error },
        };
        match engine.recover_locked(&xid, guard).await {
            Ok(outcome) => {
                if matches!(outcome, RecoveryOutcome::Stopped(_)) {
                    if let Err(error) = tasks.suspend(&reserved).await {
                        return ScheduledResult::StoreFailed { xid, error };
                    }
                }
                ScheduledResult::Recovered { xid, outcome }
            }
            Err(error) => {
                if matches!(
                    error,
                    RecoveryError::UnsupportedBranchType | RecoveryError::InvalidState
                ) {
                    if let Err(error) = tasks.suspend(&reserved).await {
                        return ScheduledResult::StoreFailed { xid, error };
                    }
                }
                ScheduledResult::RecoveryFailed { xid, error }
            }
        }
    }
    /// 参数为停止信号；使用数据库时钟周期执行，正常停止等待当前批次，硬取消保留已提交尝试。
    pub async fn run(&self, mut shutdown: watch::Receiver<bool>) -> Result<(), StoreError> {
        loop {
            if *shutdown.borrow() || shutdown.has_changed().is_err() {
                return Ok(());
            }
            for result in self.run_once().await? {
                // 后台入口必须把存储/不支持状态错误交还宿主监督，不能丢弃逐任务错误。
                match result {
                    ScheduledResult::StoreFailed { error, .. } => return Err(error),
                    ScheduledResult::RecoveryFailed {
                        error: RecoveryError::Store(error),
                        ..
                    } => return Err(error),
                    ScheduledResult::RecoveryFailed { .. } => return Err(StoreError::Corrupt),
                    _ => {}
                }
            }
            tokio::select! {
                changed=shutdown.changed()=>{ if changed.is_err()||*shutdown.borrow() { return Ok(()); } }
                _=tokio::time::sleep(Duration::from_millis(self.policy.interval_ms))=>{}
            }
        }
    }
}
