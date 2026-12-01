use crate::StoreError;
use sqlx::{MySqlPool, Row};
use std::time::Duration;
/// MySQL 持久单调编号与原请求摘要绑定回执，构造不执行迁移。
/// 对应 Java: org.apache.seata.common.util.IdWorker 的跨重启编号职责；Rust 使用数据库序列。
#[derive(Clone)]
pub struct TcIdGenerator {
    pool: MySqlPool,
}
impl TcIdGenerator {
    /// 参数为已显式安装 004 迁移的数据库池；返回共享编号器。
    pub fn new(pool: MySqlPool) -> Self {
        Self { pool }
    }
    /// 无参数；分配不复用的连接/内部编号，提交未知时保留空洞而不交付不明编号。
    pub async fn next_id(&self) -> Result<i64, StoreError> {
        self.allocate(None).await
    }
    /// 参数为原操作 ID 和原请求摘要；返回稳定编号，同操作改写请求拒绝。
    pub async fn for_operation(
        &self,
        operation: &str,
        digest: [u8; 32],
    ) -> Result<i64, StoreError> {
        if operation.is_empty()
            || operation.len() > 128
            || operation
                .chars()
                .any(|c| c.is_control() || c.is_whitespace())
        {
            return Err(StoreError::Invalid);
        }
        self.allocate(Some((operation, digest))).await
    }
    async fn lookup(&self, operation: &str, digest: [u8; 32]) -> Result<Option<i64>, StoreError> {
        let row=tokio::time::timeout(Duration::from_secs(10),sqlx::query("SELECT request_hash,allocated_id FROM seata_rs_tc_id_receipt_v1 WHERE operation_id=?").bind(operation.as_bytes()).fetch_optional(&self.pool)).await.map_err(|_|StoreError::Database)?.map_err(|_|StoreError::Database)?;
        if let Some(row) = row {
            let hash: Vec<u8> = row
                .try_get("request_hash")
                .map_err(|_| StoreError::Corrupt)?;
            let id: i64 = row
                .try_get("allocated_id")
                .map_err(|_| StoreError::Corrupt)?;
            if hash != digest {
                return Err(StoreError::OperationConflict);
            }
            if id <= 0 {
                return Err(StoreError::Corrupt);
            }
            Ok(Some(id))
        } else {
            Ok(None)
        }
    }
    async fn allocate(&self, operation: Option<(&str, [u8; 32])>) -> Result<i64, StoreError> {
        let mut committing = false;
        let result = tokio::time::timeout(
            Duration::from_secs(20),
            self.allocate_inner(operation, &mut committing),
        )
        .await
        .unwrap_or(Err(if committing {
            StoreError::CommitUnknown
        } else {
            StoreError::Database
        }));
        if result == Err(StoreError::CommitUnknown) {
            if let Some((operation, digest)) = operation {
                if let Ok(Some(id)) = self.lookup(operation, digest).await {
                    return Ok(id);
                }
            }
        }
        result
    }
    async fn allocate_inner(
        &self,
        operation: Option<(&str, [u8; 32])>,
        committing: &mut bool,
    ) -> Result<i64, StoreError> {
        let mut tx = self.pool.begin().await.map_err(|_| StoreError::Database)?;
        let id: Option<i64> =
            sqlx::query_scalar("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1 FOR UPDATE")
                .fetch_optional(&mut *tx)
                .await
                .map_err(|_| StoreError::Database)?;
        let id = id.ok_or(StoreError::Corrupt)?;
        if id <= 0 || id == i64::MAX {
            return Err(StoreError::Corrupt);
        }
        if let Some((operation, digest)) = operation {
            if let Some(row)=sqlx::query("SELECT request_hash,allocated_id FROM seata_rs_tc_id_receipt_v1 WHERE operation_id=?").bind(operation.as_bytes()).fetch_optional(&mut *tx).await.map_err(|_|StoreError::Database)? {
                let hash:Vec<u8>=row.try_get("request_hash").map_err(|_|StoreError::Corrupt)?;let previous:i64=row.try_get("allocated_id").map_err(|_|StoreError::Corrupt)?;
                if hash != digest {
                    return Err(StoreError::OperationConflict);
                }
                if previous <= 0 {
                    return Err(StoreError::Corrupt);
                }
                tx.rollback().await.map_err(|_| StoreError::Database)?;
                return Ok(previous);
            }
            sqlx::query("INSERT INTO seata_rs_tc_id_receipt_v1(operation_id,request_hash,allocated_id) VALUES(?,?,?)").bind(operation.as_bytes()).bind(digest.to_vec()).bind(id).execute(&mut *tx).await.map_err(|_|StoreError::Database)?;
        }
        sqlx::query("UPDATE seata_rs_tc_id_v1 SET next_id=? WHERE slot=1")
            .bind(id + 1)
            .execute(&mut *tx)
            .await
            .map_err(|_| StoreError::Database)?;
        *committing = true;
        tx.commit().await.map_err(|_| StoreError::CommitUnknown)?;
        Ok(id)
    }
}
