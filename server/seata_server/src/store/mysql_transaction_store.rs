use crate::lock::mysql_lock_manager;
use crate::session::{session_storable::SessionStorable, transaction_id};
use crate::{
    BranchSession, GlobalSession, SessionCondition, StoreCommand, StoreError, TransactionStore,
};
use seata_protocol::GlobalStatus;
use sha2::{Digest, Sha256};
use sqlx::mysql::MySqlRow;
use sqlx::{MySql, MySqlPool, Row, Transaction};
use std::{future::Future, time::Duration};

const MAX_PAYLOAD: usize = 65536;
const GLOBAL_SELECT:&str="SELECT g.xid,g.transaction_id,g.status,g.begin_time,g.timeout,LEFT(g.payload,65537) AS payload,g.checksum,r.revision FROM seata_rs_tc_global_v1 g JOIN seata_rs_tc_revision_v1 r ON r.xid=g.xid";

/// MySQL 单事务会话、版本及操作凭据存储；构造不执行任何 DDL。
/// 对应 Java: org.apache.seata.server.storage.db.store.DataBaseTransactionStoreManager。
#[derive(Clone)]
pub struct MySqlTransactionStore {
    pool: MySqlPool,
}

fn operation(value: &str) -> Result<(), StoreError> {
    if value.is_empty()
        || value.len() > 128
        || value.chars().any(|c| c.is_control() || c.is_whitespace())
    {
        Err(StoreError::Invalid)
    } else {
        Ok(())
    }
}
fn database(_: sqlx::Error) -> StoreError {
    StoreError::Database
}
async fn bounded<T>(future: impl Future<Output = Result<T, sqlx::Error>>) -> Result<T, StoreError> {
    tokio::time::timeout(Duration::from_secs(10), future)
        .await
        .map_err(|_| StoreError::Database)?
        .map_err(database)
}
fn encode<T: serde::Serialize>(value: &T) -> Result<Vec<u8>, StoreError> {
    let raw = serde_json::to_vec(value).map_err(|_| StoreError::Invalid)?;
    if raw.len() > MAX_PAYLOAD {
        return Err(StoreError::Invalid);
    }
    Ok(raw)
}
fn decode<T: serde::de::DeserializeOwned>(row: &MySqlRow) -> Result<T, StoreError> {
    let raw: Vec<u8> = row.try_get("payload").map_err(|_| StoreError::Corrupt)?;
    let hash: Vec<u8> = row.try_get("checksum").map_err(|_| StoreError::Corrupt)?;
    if raw.len() > MAX_PAYLOAD || Sha256::digest(&raw).as_slice() != hash {
        return Err(StoreError::Corrupt);
    }
    serde_json::from_slice(&raw).map_err(|_| StoreError::Corrupt)
}
fn global(row: MySqlRow) -> Result<(GlobalSession, u64), StoreError> {
    let value: GlobalSession = decode(&row)?;
    let xid: Vec<u8> = row.try_get("xid").map_err(|_| StoreError::Corrupt)?;
    let id: i64 = row
        .try_get("transaction_id")
        .map_err(|_| StoreError::Corrupt)?;
    let status: u8 = row.try_get("status").map_err(|_| StoreError::Corrupt)?;
    let begin: i64 = row.try_get("begin_time").map_err(|_| StoreError::Corrupt)?;
    let timeout: i32 = row.try_get("timeout").map_err(|_| StoreError::Corrupt)?;
    let revision: u64 = row.try_get("revision").map_err(|_| StoreError::Corrupt)?;
    if xid != value.xid().as_bytes()
        || id != value.transaction_id()
        || status != value.status().to_java_v1()
        || begin != value.begin_time()
        || timeout != value.timeout()
        || revision == 0
    {
        return Err(StoreError::Corrupt);
    }
    Ok((value, revision))
}
fn branch(row: MySqlRow) -> Result<BranchSession, StoreError> {
    let value: BranchSession = decode(&row)?;
    let id: i64 = row.try_get("branch_id").map_err(|_| StoreError::Corrupt)?;
    let xid: Vec<u8> = row.try_get("xid").map_err(|_| StoreError::Corrupt)?;
    if id != value.branch_id() || xid != value.xid().as_bytes() {
        return Err(StoreError::Corrupt);
    }
    Ok(value)
}
impl MySqlTransactionStore {
    /// 参数为调用者拥有的 MySQL 池；返回共享池的存储，不建表、不改变 TLS/账号策略。
    pub fn new(pool: MySqlPool) -> Self {
        Self { pool }
    }
    /// 无参数；返回同一数据库池供只读锁检查使用，不改变连接策略。
    pub(crate) fn pool(&self) -> &MySqlPool {
        &self.pool
    }

    async fn apply_inner(
        &self,
        id: &str,
        command: StoreCommand,
        committing: &mut bool,
    ) -> Result<u64, StoreError> {
        let digest = Sha256::digest(encode(&command)?).to_vec();
        let xid = command.xid().as_bytes().to_vec();
        let transaction_id = transaction_id(command.xid())?;
        let mut tx = bounded(self.pool.begin()).await?;
        // 先锁定同一 XID 的版本行，串行化该全局的命令；墓碑不随全局删除。
        // 重复版本行直接取得排他锁，避免重复 INSERT 共享锁再升级导致死锁。
        // 冲突时仅自赋版本，不覆盖任何身份；随后仍按原 XID 校验事务 ID。
        sqlx::query("INSERT INTO seata_rs_tc_revision_v1(xid,transaction_id,revision) VALUES(?,?,0) ON DUPLICATE KEY UPDATE revision=revision")
            .bind(&xid).bind(transaction_id).execute(&mut *tx).await.map_err(database)?;
        let row = sqlx::query(
            "SELECT transaction_id,revision FROM seata_rs_tc_revision_v1 WHERE xid=? FOR UPDATE",
        )
        .bind(&xid)
        .fetch_optional(&mut *tx)
        .await
        .map_err(database)?
        .ok_or(StoreError::IdentityConflict)?;
        let stored_id: i64 = row
            .try_get("transaction_id")
            .map_err(|_| StoreError::Corrupt)?;
        let revision: u64 = row.try_get("revision").map_err(|_| StoreError::Corrupt)?;
        if stored_id != transaction_id {
            return Err(StoreError::IdentityConflict);
        }
        if let Some(row) = sqlx::query(
            "SELECT xid,digest,revision FROM seata_rs_tc_receipt_v1 WHERE operation_id=?",
        )
        .bind(id.as_bytes())
        .fetch_optional(&mut *tx)
        .await
        .map_err(database)?
        {
            let old_xid: Vec<u8> = row.try_get("xid").map_err(|_| StoreError::Corrupt)?;
            let old: Vec<u8> = row.try_get("digest").map_err(|_| StoreError::Corrupt)?;
            let version: u64 = row.try_get("revision").map_err(|_| StoreError::Corrupt)?;
            if old_xid != xid || old != digest {
                return Err(StoreError::OperationConflict);
            }
            bounded(tx.rollback()).await?;
            return Ok(version);
        }
        if revision != command.expected() {
            return Err(StoreError::RevisionConflict);
        }
        let next = revision.checked_add(1).ok_or(StoreError::Invalid)?;
        let result = Self::mutate(&mut tx, &command).await;
        if let Err(error) = result {
            let _ = bounded(tx.rollback()).await;
            return Err(error);
        }
        sqlx::query("UPDATE seata_rs_tc_revision_v1 SET revision=? WHERE xid=?")
            .bind(next)
            .bind(&xid)
            .execute(&mut *tx)
            .await
            .map_err(database)?;
        crate::schedule::retry_task_store::RetryTaskStore::sync(&mut tx, &command, next).await?;
        if let Err(error) = sqlx::query(
            "INSERT INTO seata_rs_tc_receipt_v1(operation_id,xid,digest,revision) VALUES(?,?,?,?)",
        )
        .bind(id.as_bytes())
        .bind(&xid)
        .bind(&digest)
        .bind(next)
        .execute(&mut *tx)
        .await
        {
            let conflict = error.as_database_error().is_some_and(|e| {
                e.try_downcast_ref::<sqlx::mysql::MySqlDatabaseError>()
                    .is_some_and(|mysql| mysql.number() == 1062)
            });
            let _ = bounded(tx.rollback()).await;
            return Err(if conflict {
                StoreError::OperationConflict
            } else {
                StoreError::Database
            });
        }
        // 此处以后即使 Future 被取消或响应丢失，也只能查询原凭据协调。
        *committing = true;
        tx.commit().await.map_err(|_| StoreError::CommitUnknown)?;
        Ok(next)
    }

    async fn mutate(
        tx: &mut Transaction<'_, MySql>,
        command: &StoreCommand,
    ) -> Result<(), StoreError> {
        let mut parent_status = None;
        if !matches!(command, StoreCommand::CreateGlobal(_)) {
            let sql = format!("{GLOBAL_SELECT} WHERE g.xid=? FOR UPDATE");
            let row = sqlx::query(&sql)
                .bind(command.xid().as_bytes())
                .fetch_optional(&mut **tx)
                .await
                .map_err(database)?
                .ok_or(StoreError::MissingGlobal)?;
            let (old, _) = global(row)?;
            parent_status = Some(old.status());
            if let StoreCommand::UpdateGlobal { session, .. } = command {
                if !old.same_identity(session) {
                    return Err(StoreError::IdentityConflict);
                }
            }
        }
        match command {
            StoreCommand::CreateGlobal(value) => {
                value.validate()?;
                let payload = encode(value)?;
                sqlx::query("INSERT INTO seata_rs_tc_global_v1(xid,transaction_id,status,begin_time,timeout,payload,checksum) VALUES(?,?,?,?,?,?,?)").bind(value.xid().as_bytes()).bind(value.transaction_id()).bind(value.status().to_java_v1()).bind(value.begin_time()).bind(value.timeout()).bind(&payload).bind(Sha256::digest(&payload).to_vec()).execute(&mut **tx).await.map_err(database)?;
            }
            StoreCommand::UpdateGlobal { session, .. } => {
                let payload = encode(session)?;
                sqlx::query("UPDATE seata_rs_tc_global_v1 SET status=?,begin_time=?,timeout=?,payload=?,checksum=? WHERE xid=? AND transaction_id=?").bind(session.status().to_java_v1()).bind(session.begin_time()).bind(session.timeout()).bind(&payload).bind(Sha256::digest(&payload).to_vec()).bind(session.xid().as_bytes()).bind(session.transaction_id()).execute(&mut **tx).await.map_err(database)?;
            }
            StoreCommand::SaveBranch { session, .. } => {
                let parent: Option<i64> = sqlx::query_scalar(
                    "SELECT transaction_id FROM seata_rs_tc_global_v1 WHERE xid=?",
                )
                .bind(session.xid().as_bytes())
                .fetch_optional(&mut **tx)
                .await
                .map_err(database)?;
                if parent != Some(session.transaction_id()) {
                    return Err(StoreError::MissingGlobal);
                }
                let old=sqlx::query("SELECT branch_id,xid,LEFT(payload,65537) AS payload,checksum FROM seata_rs_tc_branch_v1 WHERE branch_id=? FOR UPDATE").bind(session.branch_id()).fetch_optional(&mut **tx).await.map_err(database)?;
                let exists = old.is_some();
                if let Some(row) = old {
                    if !branch(row)?.same_identity(session) {
                        return Err(StoreError::IdentityConflict);
                    }
                    mysql_lock_manager::verify(tx, session).await?;
                } else {
                    if parent_status != Some(GlobalStatus::Begin) {
                        return Err(StoreError::PhaseConflict);
                    }
                    mysql_lock_manager::acquire(tx, session).await?;
                }
                let payload = encode(session)?;
                if exists {
                    sqlx::query("UPDATE seata_rs_tc_branch_v1 SET payload=?,checksum=? WHERE branch_id=? AND xid=?").bind(&payload).bind(Sha256::digest(&payload).to_vec()).bind(session.branch_id()).bind(session.xid().as_bytes()).execute(&mut **tx).await.map_err(database)?;
                } else {
                    sqlx::query("INSERT INTO seata_rs_tc_branch_v1(branch_id,xid,payload,checksum) VALUES(?,?,?,?)").bind(session.branch_id()).bind(session.xid().as_bytes()).bind(&payload).bind(Sha256::digest(&payload).to_vec()).execute(&mut **tx).await.map_err(|e|if e.as_database_error().is_some_and(|e|e.try_downcast_ref::<sqlx::mysql::MySqlDatabaseError>().is_some_and(|mysql|mysql.number()==1062)){StoreError::IdentityConflict}else{StoreError::Database})?;
                }
            }
            StoreCommand::RemoveBranch { xid, branch_id, .. } => {
                let owner=sqlx::query("SELECT branch_id,xid,LEFT(payload,65537) AS payload,checksum FROM seata_rs_tc_branch_v1 WHERE branch_id=? FOR UPDATE").bind(branch_id).fetch_optional(&mut **tx).await.map_err(database)?;
                if let Some(row) = owner {
                    let original = branch(row)?;
                    if original.xid() != xid {
                        return Err(StoreError::IdentityConflict);
                    }
                    mysql_lock_manager::release(tx, &original).await?;
                } else {
                    mysql_lock_manager::no_claims(tx, *branch_id).await?;
                }
                sqlx::query("DELETE FROM seata_rs_tc_branch_v1 WHERE branch_id=? AND xid=?")
                    .bind(branch_id)
                    .bind(xid.as_bytes())
                    .execute(&mut **tx)
                    .await
                    .map_err(database)?;
            }
            StoreCommand::RemoveGlobal { xid, .. } => {
                let count: i64 =
                    sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_branch_v1 WHERE xid=?")
                        .bind(xid.as_bytes())
                        .fetch_one(&mut **tx)
                        .await
                        .map_err(database)?;
                if count != 0 {
                    return Err(StoreError::BranchesRemain);
                }
                let locks: i64 = sqlx::query_scalar(
                    "SELECT COUNT(*) FROM seata_rs_tc_row_lock_v1 WHERE owner_xid=?",
                )
                .bind(xid.as_bytes())
                .fetch_one(&mut **tx)
                .await
                .map_err(database)?;
                if locks != 0 {
                    return Err(StoreError::Corrupt);
                }
                let claims: i64 = sqlx::query_scalar(
                    "SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1 WHERE owner_xid=?",
                )
                .bind(xid.as_bytes())
                .fetch_one(&mut **tx)
                .await
                .map_err(database)?;
                if claims != 0 {
                    return Err(StoreError::Corrupt);
                }
                let changed = sqlx::query("DELETE FROM seata_rs_tc_global_v1 WHERE xid=?")
                    .bind(xid.as_bytes())
                    .execute(&mut **tx)
                    .await
                    .map_err(database)?;
                if changed.rows_affected() != 1 {
                    return Err(StoreError::MissingGlobal);
                }
            }
        }
        Ok(())
    }
}
impl TransactionStore for MySqlTransactionStore {
    async fn apply(&self, operation_id: &str, command: StoreCommand) -> Result<u64, StoreError> {
        operation(operation_id)?;
        command.validate()?;
        let mut committing = false;
        let result = tokio::time::timeout(
            Duration::from_secs(20),
            self.apply_inner(operation_id, command, &mut committing),
        )
        .await;
        result.unwrap_or(Err(if committing {
            StoreError::CommitUnknown
        } else {
            StoreError::Database
        }))
    }
    async fn receipt(&self, operation_id: &str) -> Result<Option<u64>, StoreError> {
        operation(operation_id)?;
        bounded(
            sqlx::query_scalar("SELECT revision FROM seata_rs_tc_receipt_v1 WHERE operation_id=?")
                .bind(operation_id.as_bytes())
                .fetch_optional(&self.pool),
        )
        .await
    }
    async fn load_global(&self, xid: &str) -> Result<Option<(GlobalSession, u64)>, StoreError> {
        transaction_id(xid)?;
        let sql = format!("{GLOBAL_SELECT} WHERE g.xid=?");
        bounded(
            sqlx::query(&sql)
                .bind(xid.as_bytes())
                .fetch_optional(&self.pool),
        )
        .await?
        .map(global)
        .transpose()
    }
    async fn load_branches(&self, xid: &str) -> Result<Vec<BranchSession>, StoreError> {
        transaction_id(xid)?;
        let rows=bounded(sqlx::query("SELECT branch_id,xid,LEFT(payload,65537) AS payload,checksum FROM seata_rs_tc_branch_v1 WHERE xid=? ORDER BY branch_id LIMIT 1025").bind(xid.as_bytes()).fetch_all(&self.pool)).await?;
        if rows.len() > 1024 {
            return Err(StoreError::Corrupt);
        }
        rows.into_iter()
            .map(|row| {
                let session = branch(row)?;
                if session.xid() != xid {
                    return Err(StoreError::Corrupt);
                }
                Ok(session)
            })
            .collect()
    }
    async fn find_globals(
        &self,
        condition: &SessionCondition,
    ) -> Result<Vec<(GlobalSession, u64)>, StoreError> {
        if condition.statuses.as_ref().is_some_and(Vec::is_empty) {
            return Ok(Vec::new());
        }
        let mut query = sqlx::QueryBuilder::<MySql>::new(GLOBAL_SELECT);
        query.push(" WHERE 1=1");
        if let Some(xid) = &condition.xid {
            query.push(" AND g.xid=").push_bind(xid.as_bytes());
        }
        if let Some(id) = condition.transaction_id {
            query.push(" AND g.transaction_id=").push_bind(id);
        }
        if let Some(statuses) = &condition.statuses {
            query.push(" AND g.status IN (");
            let mut values = query.separated(",");
            for status in statuses {
                values.push_bind(status.to_java_v1());
            }
            values.push_unseparated(")");
        }
        if let Some(time) = condition.before {
            query.push(" AND g.begin_time<").push_bind(time);
        }
        if let Some((time, id)) = condition.after {
            query
                .push(" AND (g.begin_time>")
                .push_bind(time)
                .push(" OR (g.begin_time=")
                .push_bind(time)
                .push(" AND g.transaction_id>")
                .push_bind(id)
                .push("))");
        }
        query
            .push(" ORDER BY g.begin_time,g.transaction_id LIMIT ")
            .push_bind(condition.limit);
        bounded(query.build().fetch_all(&self.pool))
            .await?
            .into_iter()
            .map(global)
            .collect()
    }
    async fn recover_pending(&self, limit: u32) -> Result<Vec<(GlobalSession, u64)>, StoreError> {
        self.find_globals(&SessionCondition::new(limit)?.with_statuses(vec![
            GlobalStatus::Begin,
            GlobalStatus::Committing,
            GlobalStatus::CommitRetrying,
            GlobalStatus::Rollbacking,
            GlobalStatus::RollbackRetrying,
            GlobalStatus::TimeoutRollbacking,
            GlobalStatus::TimeoutRollbackRetrying,
            GlobalStatus::AsyncCommitting,
        ]))
        .await
    }
}

impl std::fmt::Debug for MySqlTransactionStore {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("MySqlTransactionStore")
            .finish_non_exhaustive()
    }
}
