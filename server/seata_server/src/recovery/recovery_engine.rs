use super::recovery_guard::RecoveryGuard;
use crate::{
    BranchCallError, BranchInvoker, GlobalSession, MySqlTransactionStore, RecoveryDirection,
    RecoveryError, RecoveryOutcome, StoreCommand, StoreError, TransactionStore,
};
use seata_protocol::{BranchStatus, BranchType, GlobalStatus};
use sha2::{Digest, Sha256};
use std::time::Duration;

/// 从原数据库会话推进已决议的 AT/TCC/XA 二阶段，保留原身份和持久失败现场。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCore#doGlobalCommit/doGlobalRollback。
pub struct RecoveryEngine<I> {
    store: MySqlTransactionStore,
    invoker: I,
    call_timeout: Duration,
}

fn direction(status: GlobalStatus) -> Option<RecoveryDirection> {
    match status {
        GlobalStatus::Committing | GlobalStatus::CommitRetrying | GlobalStatus::AsyncCommitting => {
            Some(RecoveryDirection::Commit)
        }
        GlobalStatus::Rollbacking
        | GlobalStatus::RollbackRetrying
        | GlobalStatus::TimeoutRollbacking
        | GlobalStatus::TimeoutRollbackRetrying => Some(RecoveryDirection::Rollback),
        _ => None,
    }
}
fn result_status(status: GlobalStatus, success: bool) -> GlobalStatus {
    match (direction(status), success, status) {
        (Some(RecoveryDirection::Commit), true, _) => GlobalStatus::Committed,
        (Some(RecoveryDirection::Commit), false, _) => GlobalStatus::CommitFailed,
        (_, true, GlobalStatus::TimeoutRollbacking | GlobalStatus::TimeoutRollbackRetrying) => {
            GlobalStatus::TimeoutRollbacked
        }
        (_, false, GlobalStatus::TimeoutRollbacking | GlobalStatus::TimeoutRollbackRetrying) => {
            GlobalStatus::TimeoutRollbackFailed
        }
        (_, true, _) => GlobalStatus::Rollbacked,
        (_, false, _) => GlobalStatus::RollbackFailed,
    }
}
fn retry_status(status: GlobalStatus) -> GlobalStatus {
    match status {
        GlobalStatus::Committing | GlobalStatus::CommitRetrying => GlobalStatus::CommitRetrying,
        GlobalStatus::AsyncCommitting => GlobalStatus::AsyncCommitting,
        GlobalStatus::TimeoutRollbacking | GlobalStatus::TimeoutRollbackRetrying => {
            GlobalStatus::TimeoutRollbackRetrying
        }
        _ => GlobalStatus::RollbackRetrying,
    }
}
fn complete(status: BranchStatus, phase: RecoveryDirection) -> bool {
    matches!(
        (status, phase),
        (BranchStatus::PhaseTwoCommitted, RecoveryDirection::Commit)
            | (
                BranchStatus::PhaseTwoRollbacked,
                RecoveryDirection::Rollback
            )
    )
}
fn unretryable(status: BranchStatus, phase: RecoveryDirection) -> bool {
    matches!(
        (status, phase),
        (
            BranchStatus::PhaseTwoCommitFailedUnretryable,
            RecoveryDirection::Commit
        ) | (
            BranchStatus::PhaseTwoRollbackFailedUnretryable,
            RecoveryDirection::Rollback
        )
    )
}
fn retry_branch(phase: RecoveryDirection) -> BranchStatus {
    match phase {
        RecoveryDirection::Commit => BranchStatus::PhaseTwoCommitFailedRetryable,
        RecoveryDirection::Rollback => BranchStatus::PhaseTwoRollbackFailedRetryable,
    }
}

impl<I: BranchInvoker> RecoveryEngine<I> {
    /// 参数为原 MySQL 存储、调用器和单次出站正期限；返回不自动启动扫描任务的恢复器。
    pub fn new(
        store: MySqlTransactionStore,
        invoker: I,
        call_timeout: Duration,
    ) -> Result<Self, StoreError> {
        if call_timeout.is_zero()
            || std::time::Instant::now()
                .checked_add(call_timeout)
                .is_none()
        {
            return Err(StoreError::Invalid);
        }
        Ok(Self {
            store,
            invoker,
            call_timeout,
        })
    }

    /// 参数为原 XID；恢复该全局全部有界分支，返回持久结果；取消后可用同 XID 重开。
    pub async fn recover(&self, xid: &str) -> Result<RecoveryOutcome, RecoveryError> {
        crate::session::transaction_id(xid)?;
        let Some(mut guard) = RecoveryGuard::acquire(self.store.pool(), xid).await? else {
            return Ok(RecoveryOutcome::Busy);
        };
        let result = self.recover_locked(xid, &mut guard).await;
        guard.release().await;
        result
    }

    async fn current(
        &self,
        guard: &mut RecoveryGuard,
        global: &GlobalSession,
        revision: u64,
    ) -> Result<(), RecoveryError> {
        guard.check().await?;
        if self.store.load_global(global.xid()).await? != Some((global.clone(), revision)) {
            return Err(StoreError::RevisionConflict.into());
        }
        Ok(())
    }

    async fn write(
        &self,
        guard: &mut RecoveryGuard,
        kind: &str,
        branch: i64,
        command: StoreCommand,
    ) -> Result<u64, RecoveryError> {
        guard.check().await?;
        let operation = format!(
            "r:{:x}:{}:{kind}:{branch}",
            Sha256::digest(command.xid().as_bytes()),
            command.expected()
        );
        match self.store.apply(&operation, command.clone()).await {
            Ok(revision) => Ok(revision),
            Err(StoreError::CommitUnknown) => {
                // 只重放原元数据命令验证回执摘要，不重新执行 RM 业务回调。
                if self
                    .store
                    .receipt(&operation)
                    .await
                    .ok()
                    .flatten()
                    .is_some()
                {
                    return self.store.apply(&operation, command).await.map_err(
                        |error| match error {
                            StoreError::OperationConflict | StoreError::Corrupt => error.into(),
                            _ => StoreError::CommitUnknown.into(),
                        },
                    );
                }
                Err(StoreError::CommitUnknown.into())
            }
            Err(error) => Err(error.into()),
        }
    }

    async fn global_result(
        &self,
        guard: &mut RecoveryGuard,
        global: GlobalSession,
        revision: u64,
        status: GlobalStatus,
    ) -> Result<(), RecoveryError> {
        self.write(
            guard,
            "global-status",
            0,
            StoreCommand::UpdateGlobal {
                session: global.with_status(status),
                expected_revision: revision,
            },
        )
        .await?;
        Ok(())
    }

    /// 参数为原 XID 和已取得的同一恢复保护；供调度器复用保护，避免重复取得自身锁。
    pub(crate) async fn recover_locked(
        &self,
        xid: &str,
        guard: &mut RecoveryGuard,
    ) -> Result<RecoveryOutcome, RecoveryError> {
        let (global, mut revision) = self
            .store
            .load_global(xid)
            .await?
            .ok_or(StoreError::MissingGlobal)?;
        let Some(phase) = direction(global.status()) else {
            return Ok(RecoveryOutcome::Idle(global.status()));
        };
        let mut branches = self.store.load_branches(xid).await?;
        if branches.iter().any(|branch| {
            matches!(
                branch.branch_type(),
                BranchType::Saga | BranchType::SagaAnnotation
            )
        }) {
            return Err(RecoveryError::UnsupportedBranchType);
        }
        if phase == RecoveryDirection::Rollback {
            branches.reverse();
        }
        for branch in branches {
            self.current(guard, &global, revision).await?;
            if branch.status() == BranchStatus::StopRetry {
                return Ok(RecoveryOutcome::Stopped(global.status()));
            }
            if unretryable(branch.status(), phase) {
                let status = result_status(global.status(), false);
                self.global_result(guard, global, revision, status).await?;
                return Ok(RecoveryOutcome::Failed(status));
            }
            if matches!(
                (branch.status(), phase),
                (BranchStatus::PhaseTwoCommitted, RecoveryDirection::Rollback)
                    | (BranchStatus::PhaseTwoRollbacked, RecoveryDirection::Commit)
            ) {
                return Err(RecoveryError::InvalidState);
            }
            let already_done = complete(branch.status(), phase)
                || branch.status() == BranchStatus::PhaseOneFailed
                || (phase == RecoveryDirection::Commit
                    && branch.branch_type() == BranchType::Xa
                    && branch.status() == BranchStatus::PhaseOneReadOnly);
            if !already_done {
                let response =
                    tokio::time::timeout(self.call_timeout, self.invoker.invoke(&branch, phase))
                        .await
                        .unwrap_or(Err(BranchCallError::Unavailable));
                self.current(guard, &global, revision).await?;
                let status = match response {
                    Ok(status) if complete(status, phase) || unretryable(status, phase) => status,
                    Ok(status)
                        if matches!(
                            (status, phase),
                            (
                                BranchStatus::PhaseTwoCommitFailedXaerNotaRetryable,
                                RecoveryDirection::Commit
                            ) | (
                                BranchStatus::PhaseTwoRollbackFailedXaerNotaRetryable,
                                RecoveryDirection::Rollback
                            )
                        ) =>
                    {
                        status
                    }
                    _ => retry_branch(phase),
                };
                revision = self
                    .write(
                        guard,
                        "branch-result",
                        branch.branch_id(),
                        StoreCommand::SaveBranch {
                            session: branch.clone().with_status(status),
                            expected_revision: revision,
                        },
                    )
                    .await?;
                if !complete(status, phase) {
                    let failed = unretryable(status, phase);
                    let status = if failed {
                        result_status(global.status(), false)
                    } else {
                        retry_status(global.status())
                    };
                    self.global_result(guard, global, revision, status).await?;
                    return Ok(if failed {
                        RecoveryOutcome::Failed(status)
                    } else {
                        RecoveryOutcome::Retrying(status)
                    });
                }
            }
            revision = self
                .write(
                    guard,
                    "branch-remove",
                    branch.branch_id(),
                    StoreCommand::RemoveBranch {
                        xid: xid.into(),
                        branch_id: branch.branch_id(),
                        expected_revision: revision,
                    },
                )
                .await?;
        }
        self.current(guard, &global, revision).await?;
        let status = result_status(global.status(), true);
        self.global_result(guard, global, revision, status).await?;
        Ok(RecoveryOutcome::Completed(status))
    }
}
