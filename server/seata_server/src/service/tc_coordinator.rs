use super::{tc_batch::TcBatch, tc_principal::TcPrincipal};
use crate::{
    recovery::RecoveryGuard, BranchSession, GlobalSession, LockManager, MySqlTransactionStore,
    RecoveryEngine, RmChannelRegistry, StoreCommand, StoreError, TcIdGenerator, TcRole,
    TcServiceError, TransactionStore,
};
use seata_protocol::protocol::MergeResultMessage;
use seata_protocol::transaction::{
    AbstractTransactionResponse, BranchRegisterResponse, BranchReportResponse, GlobalBeginResponse,
    GlobalCommitResponse, GlobalLockQueryResponse, GlobalRollbackResponse, GlobalStatusResponse,
};
use seata_protocol::{
    BranchStatus, BranchType, GlobalStatus, Message, ResultCode, TransactionExceptionCode,
};
use seata_transport::ResourceKey;
use sha2::{Digest, Sha256};
use std::{collections::HashSet, net::SocketAddr, time::Duration};

/// 已注册身份约束下的原生事务协调；先持久决议，再复用原恢复核心。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator/DefaultCore 的请求职责。
pub(crate) struct TcCoordinator {
    store: MySqlTransactionStore,
    ids: TcIdGenerator,
    advertised: SocketAddr,
    engine: RecoveryEngine<RmChannelRegistry>,
}
fn success() -> AbstractTransactionResponse {
    AbstractTransactionResponse {
        result_code: ResultCode::Success,
        msg: None,
        transaction_exception_code: TransactionExceptionCode::Unknown,
    }
}
fn rejection(error: &TcServiceError) -> AbstractTransactionResponse {
    let code = match error {
        TcServiceError::Store(StoreError::LockConflict) => {
            TransactionExceptionCode::LockKeyConflict
        }
        TcServiceError::Missing => TransactionExceptionCode::GlobalTransactionNotExist,
        TcServiceError::Conflict
        | TcServiceError::Store(StoreError::PhaseConflict | StoreError::RevisionConflict) => {
            TransactionExceptionCode::GlobalTransactionNotActive
        }
        _ => TransactionExceptionCode::GlobalTransactionStatusInvalid,
    };
    AbstractTransactionResponse {
        result_code: ResultCode::Failed,
        msg: Some("TC request rejected".into()),
        transaction_exception_code: code,
    }
}
impl TcCoordinator {
    /// 参数为原存储、发布地址、已验证通道目录和调用期限；返回不监听网络的协调器。
    pub(crate) fn new(
        store: MySqlTransactionStore,
        advertised: SocketAddr,
        channels: RmChannelRegistry,
        timeout: Duration,
    ) -> Result<Self, TcServiceError> {
        Ok(Self {
            ids: TcIdGenerator::new(store.pool().clone()),
            engine: RecoveryEngine::new(store.clone(), channels, timeout)?,
            store,
            advertised,
        })
    }
    /// 参数为经注册身份、资源集合、原操作/摘要及消息；未知结果返回错误以关闭通道。
    pub(crate) async fn dispatch(
        &self,
        principal: &TcPrincipal,
        resources: &HashSet<ResourceKey>,
        operation: &str,
        digest: [u8; 32],
        message: Message,
    ) -> Result<Message, TcServiceError> {
        if let Message::MergedWarpMessage(batch) = message {
            if !TcBatch::valid(&batch) {
                return Err(TcServiceError::Invalid);
            }
            let mut replies = Vec::with_capacity(batch.msgs.len());
            for (index, (child, child_id)) in batch.msgs.into_iter().zip(batch.msg_ids).enumerate()
            {
                // 原父帧、顺序与有符号子编号共同绑定回执，禁止改写一个子请求再重用操作 ID。
                let mut hash = Sha256::new();
                hash.update(b"seata-rust.tc-child.v1");
                hash.update(digest);
                hash.update((index as u64).to_be_bytes());
                hash.update(child_id.to_be_bytes());
                replies.push(
                    self.dispatch_single(
                        principal,
                        resources,
                        &format!("{operation}:child:{child_id}"),
                        hash.finalize().into(),
                        child,
                    )
                    .await?,
                );
            }
            return Ok(Message::MergeResultMessage(MergeResultMessage {
                msgs: Some(replies),
            }));
        }
        self.dispatch_single(principal, resources, operation, digest, message)
            .await
    }
    async fn dispatch_single(
        &self,
        principal: &TcPrincipal,
        resources: &HashSet<ResourceKey>,
        operation: &str,
        digest: [u8; 32],
        message: Message,
    ) -> Result<Message, TcServiceError> {
        match self
            .execute(principal, resources, operation, digest, message.clone())
            .await
        {
            Ok(reply) => Ok(reply),
            Err(
                error @ (TcServiceError::Unknown
                | TcServiceError::Store(
                    StoreError::CommitUnknown | StoreError::Database | StoreError::Corrupt,
                )),
            ) => Err(error),
            Err(error) => {
                let prefix = rejection(&error);
                Ok(match message {
                    Message::GlobalBeginRequest(_) => {
                        Message::GlobalBeginResponse(GlobalBeginResponse {
                            response: prefix,
                            xid: None,
                            extra_data: None,
                        })
                    }
                    Message::BranchRegisterRequest(_) => {
                        Message::BranchRegisterResponse(BranchRegisterResponse {
                            response: prefix,
                            branch_id: 0,
                        })
                    }
                    Message::BranchReportRequest(_) => {
                        Message::BranchReportResponse(BranchReportResponse { response: prefix })
                    }
                    Message::GlobalCommitRequest(_) => {
                        Message::GlobalCommitResponse(GlobalCommitResponse {
                            response: prefix,
                            global_status: GlobalStatus::Unknown,
                        })
                    }
                    Message::GlobalRollbackRequest(_) => {
                        Message::GlobalRollbackResponse(GlobalRollbackResponse {
                            response: prefix,
                            global_status: GlobalStatus::Unknown,
                        })
                    }
                    Message::GlobalStatusRequest(_) => {
                        Message::GlobalStatusResponse(GlobalStatusResponse {
                            response: prefix,
                            global_status: GlobalStatus::Unknown,
                        })
                    }
                    Message::GlobalLockQueryRequest(_) => {
                        Message::GlobalLockQueryResponse(GlobalLockQueryResponse {
                            response: prefix,
                            lockable: false,
                        })
                    }
                    _ => return Err(error),
                })
            }
        }
    }
    fn resource<'a>(
        principal: &TcPrincipal,
        registered: &HashSet<ResourceKey>,
        kind: BranchType,
        resource: Option<&'a str>,
    ) -> Result<&'a str, TcServiceError> {
        if principal.role != TcRole::Rm {
            return Err(TcServiceError::Denied);
        }
        if matches!(kind, BranchType::Saga | BranchType::SagaAnnotation) {
            return Err(TcServiceError::Unsupported);
        }
        let resource = resource.ok_or(TcServiceError::Invalid)?;
        let key = ResourceKey::new(kind, resource.into()).map_err(|_| TcServiceError::Invalid)?;
        if !principal.resources.contains(&key) || !registered.contains(&key) {
            return Err(TcServiceError::Denied);
        }
        Ok(resource)
    }
    async fn now_ms(&self) -> Result<i64, TcServiceError> {
        tokio::time::timeout(
            Duration::from_secs(10),
            sqlx::query_scalar("SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS SIGNED)")
                .fetch_one(self.store.pool()),
        )
        .await
        .map_err(|_| TcServiceError::Store(StoreError::Database))?
        .map_err(|_| TcServiceError::Store(StoreError::Database))
    }
    async fn tm_global(
        &self,
        principal: &TcPrincipal,
        xid: &str,
    ) -> Result<Option<(GlobalSession, u64)>, TcServiceError> {
        if !principal.accepts_role(TcRole::Tm) {
            return Err(TcServiceError::Denied);
        }
        let global = self.store.load_global(xid).await?;
        if global.as_ref().is_some_and(|(session, _)| {
            session.application_id() != Some(principal.application_id.as_str())
                || session.transaction_service_group() != Some(principal.group.as_str())
        }) {
            return Err(TcServiceError::Denied);
        }
        Ok(global)
    }
    async fn rm_global(
        &self,
        principal: &TcPrincipal,
        xid: &str,
    ) -> Result<(GlobalSession, u64), TcServiceError> {
        if principal.role != TcRole::Rm {
            return Err(TcServiceError::Denied);
        }
        let global = self
            .store
            .load_global(xid)
            .await?
            .ok_or(TcServiceError::Missing)?;
        if global.0.transaction_service_group() != Some(principal.group.as_str()) {
            return Err(TcServiceError::Denied);
        }
        Ok(global)
    }
    async fn execute(
        &self,
        p: &TcPrincipal,
        resources: &HashSet<ResourceKey>,
        operation: &str,
        digest: [u8; 32],
        message: Message,
    ) -> Result<Message, TcServiceError> {
        Ok(match message {
            Message::GlobalBeginRequest(request) => {
                if !p.accepts_role(TcRole::Tm) {
                    return Err(TcServiceError::Denied);
                }
                if request.timeout <= 0 {
                    return Err(TcServiceError::Invalid);
                }
                let id = self
                    .ids
                    .for_operation(&format!("{operation}:id"), digest)
                    .await?;
                let xid = format!("{}:{id}", self.advertised);
                if self.store.load_global(&xid).await?.is_none()
                    && self.store.receipt(operation).await?.is_none()
                {
                    let session = GlobalSession::new(
                        xid.clone(),
                        id,
                        GlobalStatus::Begin,
                        request.timeout,
                        self.now_ms().await?,
                    )?
                    .with_application(
                        Some(p.application_id.clone()),
                        Some(p.group.clone()),
                        request.transaction_name,
                        None,
                    )?;
                    self.store
                        .apply(operation, StoreCommand::CreateGlobal(session))
                        .await?;
                }
                Message::GlobalBeginResponse(GlobalBeginResponse {
                    response: success(),
                    xid: Some(xid),
                    extra_data: None,
                })
            }
            Message::BranchRegisterRequest(request) => {
                let resource = Self::resource(
                    p,
                    resources,
                    request.branch_type,
                    request.resource_id.as_deref(),
                )?;
                let xid = request.xid.as_deref().ok_or(TcServiceError::Invalid)?;
                let (global, revision) = self.rm_global(p, xid).await?;
                if global.status() != GlobalStatus::Begin
                    || i128::from(global.begin_time()) + i128::from(global.timeout())
                        < i128::from(self.now_ms().await?)
                {
                    return Err(TcServiceError::Conflict);
                }
                let id = self
                    .ids
                    .for_operation(&format!("{operation}:id"), digest)
                    .await?;
                let branch = BranchSession::new(
                    xid.into(),
                    global.transaction_id(),
                    id,
                    request.branch_type,
                    BranchStatus::Registered,
                )?
                .with_context(
                    None,
                    Some(resource.into()),
                    request.lock_key,
                    Some(p.client_id.clone()),
                    request.application_data,
                )?;
                self.store
                    .apply(
                        operation,
                        StoreCommand::SaveBranch {
                            session: branch,
                            expected_revision: revision,
                        },
                    )
                    .await?;
                Message::BranchRegisterResponse(BranchRegisterResponse {
                    response: success(),
                    branch_id: id,
                })
            }
            Message::BranchReportRequest(request) => {
                let xid = request.xid.as_deref().ok_or(TcServiceError::Invalid)?;
                let (_, revision) = self.rm_global(p, xid).await?;
                let branch = self
                    .store
                    .load_branches(xid)
                    .await?
                    .into_iter()
                    .find(|branch| branch.branch_id() == request.branch_id)
                    .ok_or(TcServiceError::Missing)?;
                // Java 2.5 AbstractResourceManager#branchReport 省略类型与资源，默认 AT。
                // 仅兼容该缺省形态；授权始终使用原持久分支的类型、资源和拥有者。
                let legacy_default_type = request.branch_type == BranchType::At
                    && request.resource_id.is_none()
                    && matches!(branch.branch_type(), BranchType::Tcc | BranchType::Xa);
                if branch.client_id() != Some(p.client_id.as_str())
                    || (branch.branch_type() != request.branch_type && !legacy_default_type)
                    || request
                        .resource_id
                        .as_deref()
                        .is_some_and(|resource| Some(resource) != branch.resource_id())
                {
                    return Err(TcServiceError::Denied);
                }
                Self::resource(p, resources, branch.branch_type(), branch.resource_id())?;
                let branch = branch
                    .with_status(request.status)
                    .with_application_data(request.application_data)?;
                self.store
                    .apply(
                        operation,
                        StoreCommand::SaveBranch {
                            session: branch,
                            expected_revision: revision,
                        },
                    )
                    .await?;
                Message::BranchReportResponse(BranchReportResponse {
                    response: success(),
                })
            }
            Message::GlobalLockQueryRequest(request) => {
                Self::resource(
                    p,
                    resources,
                    request.branch_type,
                    request.resource_id.as_deref(),
                )?;
                let xid = request.xid.as_deref().ok_or(TcServiceError::Invalid)?;
                self.rm_global(p, xid).await?;
                let lockable = self
                    .store
                    .is_lockable(
                        xid,
                        request.resource_id.as_deref(),
                        request.lock_key.as_deref(),
                    )
                    .await?;
                Message::GlobalLockQueryResponse(GlobalLockQueryResponse {
                    response: success(),
                    lockable,
                })
            }
            Message::GlobalStatusRequest(request) => {
                let status = self
                    .tm_global(p, request.xid.as_deref().ok_or(TcServiceError::Invalid)?)
                    .await?
                    .map_or(GlobalStatus::Finished, |(global, _)| global.status());
                Message::GlobalStatusResponse(GlobalStatusResponse {
                    response: success(),
                    global_status: status,
                })
            }
            Message::GlobalCommitRequest(request) => {
                Message::GlobalCommitResponse(GlobalCommitResponse {
                    response: success(),
                    global_status: self
                        .end(
                            p,
                            request.xid.as_deref().ok_or(TcServiceError::Invalid)?,
                            operation,
                            true,
                        )
                        .await?,
                })
            }
            Message::GlobalRollbackRequest(request) => {
                Message::GlobalRollbackResponse(GlobalRollbackResponse {
                    response: success(),
                    global_status: self
                        .end(
                            p,
                            request.xid.as_deref().ok_or(TcServiceError::Invalid)?,
                            operation,
                            false,
                        )
                        .await?,
                })
            }
            _ => return Err(TcServiceError::Unsupported),
        })
    }
    async fn end(
        &self,
        p: &TcPrincipal,
        xid: &str,
        operation: &str,
        commit: bool,
    ) -> Result<GlobalStatus, TcServiceError> {
        let existing = self.tm_global(p, xid).await?;
        if existing.is_none() {
            return Ok(GlobalStatus::Finished);
        }
        let Some(mut guard) = RecoveryGuard::acquire(self.store.pool(), xid).await? else {
            return Err(TcServiceError::Conflict);
        };
        let result = self.end_locked(p, xid, operation, commit, &mut guard).await;
        guard.release().await;
        result
    }
    async fn end_locked(
        &self,
        p: &TcPrincipal,
        xid: &str,
        operation: &str,
        commit: bool,
        guard: &mut RecoveryGuard,
    ) -> Result<GlobalStatus, TcServiceError> {
        for _ in 0..4 {
            let Some((global, revision)) = self.tm_global(p, xid).await? else {
                return Ok(GlobalStatus::Finished);
            };
            if global.status() != GlobalStatus::Begin {
                break;
            }
            let expired = i128::from(global.begin_time()) + i128::from(global.timeout())
                < i128::from(self.now_ms().await?);
            let target = if commit && expired {
                GlobalStatus::TimeoutRollbacking
            } else if commit {
                GlobalStatus::Committing
            } else {
                GlobalStatus::Rollbacking
            };
            guard.check().await?;
            match self
                .store
                .apply(
                    operation,
                    StoreCommand::UpdateGlobal {
                        session: global.with_status(target),
                        expected_revision: revision,
                    },
                )
                .await
            {
                Ok(_) => break,
                Err(StoreError::RevisionConflict) => continue,
                Err(error) => return Err(error.into()),
            }
        }
        let status = self
            .tm_global(p, xid)
            .await?
            .ok_or(TcServiceError::Missing)?
            .0
            .status();
        if status == GlobalStatus::Begin {
            return Err(TcServiceError::Conflict);
        }
        if self.engine.recover_locked(xid, guard).await.is_err() {
            return Err(TcServiceError::Unknown);
        }
        Ok(self
            .tm_global(p, xid)
            .await?
            .ok_or(TcServiceError::Unknown)?
            .0
            .status())
    }
}
