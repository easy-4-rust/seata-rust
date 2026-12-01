use crate::{BranchCallError, BranchInvoker, BranchSession, RecoveryDirection};
use seata_protocol::transaction::{BranchCommitRequest, BranchRollbackRequest};
use seata_protocol::{BranchStatus, BranchType, Message, ResultCode};
use seata_transport::ConnectionHandle;
use std::time::Duration;

/// 绑定明确客户端、资源和类型的原生 V1 调用器；构造不宣称连接已认证。
/// 对应 Java: org.apache.seata.server.coordinator.AbstractCore 的 RM 通道调用职责。
pub struct NativeBranchInvoker {
    connection: ConnectionHandle,
    client_id: String,
    resource_id: String,
    branch_type: BranchType,
    timeout: Duration,
}

impl NativeBranchInvoker {
    /// 参数为外部提供的原 RM 连接、路由身份和正超时；返回不可换绑的单资源调用器。
    pub fn new(
        connection: ConnectionHandle,
        client_id: String,
        resource_id: String,
        branch_type: BranchType,
        timeout: Duration,
    ) -> Result<Self, BranchCallError> {
        if client_id.is_empty()
            || client_id.chars().count() > 64
            || resource_id.is_empty()
            || resource_id.chars().count() > 256
            || timeout.is_zero()
            || std::time::Instant::now().checked_add(timeout).is_none()
        {
            return Err(BranchCallError::InvalidInput);
        }
        Ok(Self {
            connection,
            client_id,
            resource_id,
            branch_type,
            timeout,
        })
    }
}

impl BranchInvoker for NativeBranchInvoker {
    async fn invoke(
        &self,
        branch: &BranchSession,
        direction: RecoveryDirection,
    ) -> Result<BranchStatus, BranchCallError> {
        if branch.client_id() != Some(self.client_id.as_str())
            || branch.resource_id() != Some(self.resource_id.as_str())
            || branch.branch_type() != self.branch_type
        {
            return Err(BranchCallError::IdentityMismatch);
        }
        let request = match direction {
            RecoveryDirection::Commit => Message::BranchCommitRequest(BranchCommitRequest {
                xid: branch.xid().into(),
                branch_id: branch.branch_id(),
                branch_type: branch.branch_type(),
                resource_id: self.resource_id.clone(),
                application_data: branch.application_data().map(str::to_owned),
            }),
            RecoveryDirection::Rollback => Message::BranchRollbackRequest(BranchRollbackRequest {
                xid: branch.xid().into(),
                branch_id: branch.branch_id(),
                branch_type: branch.branch_type(),
                resource_id: self.resource_id.clone(),
                application_data: branch.application_data().map(str::to_owned),
            }),
        };
        let reply = self
            .connection
            .request(request, self.timeout)
            .await
            .map_err(|_| BranchCallError::Unavailable)?;
        let (prefix, xid, branch_id, status) = match (direction, reply.body) {
            (RecoveryDirection::Commit, Some(Message::BranchCommitResponse(response))) => (
                response.response,
                response.xid,
                response.branch_id,
                response.branch_status,
            ),
            (RecoveryDirection::Rollback, Some(Message::BranchRollbackResponse(response))) => (
                response.response,
                response.xid,
                response.branch_id,
                response.branch_status,
            ),
            _ => return Err(BranchCallError::IdentityMismatch),
        };
        if prefix.result_code != ResultCode::Success {
            return Err(BranchCallError::Rejected);
        }
        if xid.as_deref() != Some(branch.xid()) || branch_id != branch.branch_id() {
            return Err(BranchCallError::IdentityMismatch);
        }
        Ok(status)
    }
}

impl std::fmt::Debug for NativeBranchInvoker {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("NativeBranchInvoker")
            .field("branch_type", &self.branch_type)
            .finish_non_exhaustive()
    }
}
