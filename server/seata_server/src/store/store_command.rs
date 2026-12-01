use crate::session::{session_storable::SessionStorable, transaction_id};
use crate::{BranchSession, GlobalSession, StoreError};
use serde::Serialize;

/// 单个原子会话命令；期望版本与原操作标识共同约束重放。
/// 对应 Java: org.apache.seata.server.store.TransactionStoreManager.LogOperation。
#[derive(Clone, Serialize)]
#[serde(tag = "operation", content = "data", rename_all = "snake_case")]
pub enum StoreCommand {
    /// 创建尚未使用的全局身份。
    CreateGlobal(GlobalSession),
    /// 在原全局版本上更新完整会话。
    UpdateGlobal {
        /// 新会话字段。
        session: GlobalSession,
        /// 必须匹配的原全局版本。
        expected_revision: u64,
    },
    /// 在原全局下添加或更新同一分支，禁止改变注册身份。
    SaveBranch {
        /// 原分支会话。
        session: BranchSession,
        /// 原全局版本。
        expected_revision: u64,
    },
    /// 删除原全局所属的分支。
    RemoveBranch {
        /// 原全局 XID。
        xid: String,
        /// 原分支 ID。
        branch_id: i64,
        /// 原全局版本。
        expected_revision: u64,
    },
    /// 仅在无分支时删除全局；版本墓碑及操作凭据继续保留。
    RemoveGlobal {
        /// 原全局 XID。
        xid: String,
        /// 原全局版本。
        expected_revision: u64,
    },
}
impl StoreCommand {
    /// 无参数；返回命令所属的原全局 XID。
    pub(crate) fn xid(&self) -> &str {
        match self {
            Self::CreateGlobal(s) | Self::UpdateGlobal { session: s, .. } => s.xid(),
            Self::SaveBranch { session, .. } => session.xid(),
            Self::RemoveBranch { xid, .. } | Self::RemoveGlobal { xid, .. } => xid,
        }
    }
    /// 无参数；返回期望版本，首次创建必须为零。
    pub(crate) fn expected(&self) -> u64 {
        match self {
            Self::CreateGlobal(_) => 0,
            Self::UpdateGlobal {
                expected_revision, ..
            }
            | Self::SaveBranch {
                expected_revision, ..
            }
            | Self::RemoveBranch {
                expected_revision, ..
            }
            | Self::RemoveGlobal {
                expected_revision, ..
            } => *expected_revision,
        }
    }
    /// 无参数；返回身份、版本及完整会话输入的校验结果。
    pub(crate) fn validate(&self) -> Result<(), StoreError> {
        transaction_id(self.xid())?;
        if !matches!(self, Self::CreateGlobal(_)) && self.expected() == 0 {
            return Err(StoreError::Invalid);
        }
        match self {
            Self::CreateGlobal(s) | Self::UpdateGlobal { session: s, .. } => s.validate(),
            Self::SaveBranch { session, .. } => session.validate(),
            Self::RemoveBranch { branch_id, .. } if *branch_id <= 0 => Err(StoreError::Invalid),
            _ => Ok(()),
        }
    }
}

impl std::fmt::Debug for StoreCommand {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        let kind = match self {
            Self::CreateGlobal(_) => "create_global",
            Self::UpdateGlobal { .. } => "update_global",
            Self::SaveBranch { .. } => "save_branch",
            Self::RemoveBranch { .. } => "remove_branch",
            Self::RemoveGlobal { .. } => "remove_global",
        };
        f.debug_struct("StoreCommand")
            .field("kind", &kind)
            .field("expected_revision", &self.expected())
            .finish_non_exhaustive()
    }
}
