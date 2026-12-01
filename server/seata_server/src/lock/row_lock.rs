use crate::{BranchSession, StoreError};
use seata_protocol::BranchType;
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;

/// 资源、表、主键三元组的原始身份；摘要只作索引，读取仍逐字段核对。
/// 对应 Java: org.apache.seata.core.lock.RowLock。
#[derive(Clone, PartialEq, Eq, PartialOrd, Ord)]
pub(crate) struct RowLock {
    pub(crate) resource_id: String,
    pub(crate) table_name: String,
    pub(crate) primary_key: String,
}

impl RowLock {
    /// 参数为完整分支；返回 AT 分支排序去重后的全部锁，其他类型返回空集合。
    pub(crate) fn for_branch(session: &BranchSession) -> Result<Vec<Self>, StoreError> {
        if session.branch_type() != BranchType::At {
            return Ok(Vec::new());
        }
        Self::parse(session.resource_id(), session.lock_key())
    }

    /// 参数为资源与 Java 锁键；完整解析并返回最多 1024 行，畸形后缀整体拒绝。
    pub(crate) fn parse(
        resource: Option<&str>,
        key: Option<&str>,
    ) -> Result<Vec<Self>, StoreError> {
        let Some(key) = key.filter(|key| !key.trim().is_empty()) else {
            return Ok(Vec::new());
        };
        let resource = resource
            .filter(|value| !value.trim().is_empty())
            .ok_or(StoreError::Invalid)?;
        if resource.len() > 1024
            || key.chars().count() > 4096
            || resource.chars().any(char::is_control)
        {
            return Err(StoreError::Invalid);
        }
        let mut locks = BTreeSet::new();
        let mut count = 0;
        for group in key.split_terminator(';') {
            let (table, primary_keys) = group.split_once(':').ok_or(StoreError::Invalid)?;
            if table.trim().is_empty()
                || table.len() > 256
                || table.chars().any(char::is_control)
                || primary_keys.trim().is_empty()
            {
                return Err(StoreError::Invalid);
            }
            for pk in primary_keys.split_terminator(',') {
                count += 1;
                if count > 1024
                    || pk.trim().is_empty()
                    || pk.len() > 512
                    || pk.chars().any(char::is_control)
                {
                    return Err(StoreError::Invalid);
                }
                locks.insert(Self {
                    resource_id: resource.into(),
                    table_name: table.into(),
                    primary_key: pk.into(),
                });
            }
        }
        if locks.is_empty() {
            return Err(StoreError::Invalid);
        }
        Ok(locks.into_iter().collect())
    }

    /// 无参数；返回按字段字节长度编码的 SHA-256 索引，避免分隔符拼接歧义。
    pub(crate) fn row_key(&self) -> Vec<u8> {
        let mut hash = Sha256::new();
        for value in [&self.resource_id, &self.table_name, &self.primary_key] {
            hash.update((value.len() as u64).to_be_bytes());
            hash.update(value.as_bytes());
        }
        hash.finalize().to_vec()
    }
}
