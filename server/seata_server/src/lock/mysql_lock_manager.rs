use super::row_lock::RowLock;
use crate::session::transaction_id;
use crate::{BranchSession, LockManager, MySqlTransactionStore, StoreError};
use sqlx::{mysql::MySqlRow, MySql, Row, Transaction};
use std::{collections::BTreeSet, time::Duration};

const SELECT_ROW: &str = "SELECT row_key,resource_id,table_name,primary_key,owner_xid FROM seata_rs_tc_row_lock_v1 WHERE row_key=?";

fn database(_: sqlx::Error) -> StoreError {
    StoreError::Database
}

fn owner(row: &MySqlRow, lock: &RowLock) -> Result<Vec<u8>, StoreError> {
    for (field, expected) in [
        ("row_key", lock.row_key()),
        ("resource_id", lock.resource_id.as_bytes().to_vec()),
        ("table_name", lock.table_name.as_bytes().to_vec()),
        ("primary_key", lock.primary_key.as_bytes().to_vec()),
    ] {
        let actual: Vec<u8> = row.try_get(field).map_err(|_| StoreError::Corrupt)?;
        if actual != expected {
            return Err(StoreError::Corrupt);
        }
    }
    let xid: Vec<u8> = row.try_get("owner_xid").map_err(|_| StoreError::Corrupt)?;
    transaction_id(std::str::from_utf8(&xid).map_err(|_| StoreError::Corrupt)?)
        .map_err(|_| StoreError::Corrupt)?;
    Ok(xid)
}

/// 参数为原事务及分支 ID；确认缺失分支没有遗留锁声明，返回一致性校验结果。
pub(crate) async fn no_claims(
    tx: &mut Transaction<'_, MySql>,
    branch_id: i64,
) -> Result<(), StoreError> {
    let count: i64 =
        sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1 WHERE branch_id=?")
            .bind(branch_id)
            .fetch_one(&mut **tx)
            .await
            .map_err(database)?;
    if count != 0 {
        return Err(StoreError::Corrupt);
    }
    Ok(())
}

/// 参数为原事务及新分支；原子取得完整锁集合并保存分支声明，失败由外层回滚。
pub(crate) async fn acquire(
    tx: &mut Transaction<'_, MySql>,
    session: &BranchSession,
) -> Result<(), StoreError> {
    no_claims(tx, session.branch_id()).await?;
    for lock in RowLock::for_branch(session)? {
        let key = lock.row_key();
        let insert = sqlx::query("INSERT INTO seata_rs_tc_row_lock_v1(row_key,resource_id,table_name,primary_key,owner_xid) VALUES(?,?,?,?,?)")
            .bind(&key).bind(lock.resource_id.as_bytes()).bind(lock.table_name.as_bytes()).bind(lock.primary_key.as_bytes()).bind(session.xid().as_bytes()).execute(&mut **tx).await;
        if let Err(error) = insert {
            if !error.as_database_error().is_some_and(|error| {
                error
                    .try_downcast_ref::<sqlx::mysql::MySqlDatabaseError>()
                    .is_some_and(|error| error.number() == 1062)
            }) {
                return Err(StoreError::Database);
            }
        }
        // 唯一键写锁与 FOR UPDATE 共同仲裁并发，不依赖先查询得到的可用性判断。
        let row = sqlx::query(&format!("{SELECT_ROW} FOR UPDATE"))
            .bind(&key)
            .fetch_one(&mut **tx)
            .await
            .map_err(database)?;
        if owner(&row, &lock)? != session.xid().as_bytes() {
            return Err(StoreError::LockConflict);
        }
        sqlx::query(
            "INSERT INTO seata_rs_tc_lock_claim_v1(row_key,branch_id,owner_xid) VALUES(?,?,?)",
        )
        .bind(&key)
        .bind(session.branch_id())
        .bind(session.xid().as_bytes())
        .execute(&mut **tx)
        .await
        .map_err(database)?;
    }
    Ok(())
}

/// 参数为原事务及已登记分支；返回精确锁集合，丢失/多余/换绑均拒绝，不自动修复。
pub(crate) async fn verify(
    tx: &mut Transaction<'_, MySql>,
    session: &BranchSession,
) -> Result<Vec<RowLock>, StoreError> {
    let locks = RowLock::for_branch(session)?;
    let expected: BTreeSet<Vec<u8>> = locks.iter().map(RowLock::row_key).collect();
    let claims = sqlx::query("SELECT row_key,owner_xid FROM seata_rs_tc_lock_claim_v1 WHERE branch_id=? ORDER BY row_key LIMIT 1025 FOR UPDATE").bind(session.branch_id()).fetch_all(&mut **tx).await.map_err(database)?;
    let mut actual = BTreeSet::new();
    for row in claims {
        let key: Vec<u8> = row.try_get("row_key").map_err(|_| StoreError::Corrupt)?;
        let xid: Vec<u8> = row.try_get("owner_xid").map_err(|_| StoreError::Corrupt)?;
        if xid != session.xid().as_bytes() {
            return Err(StoreError::Corrupt);
        }
        actual.insert(key);
    }
    if actual != expected {
        return Err(StoreError::Corrupt);
    }
    for lock in &locks {
        let row = sqlx::query(&format!("{SELECT_ROW} FOR UPDATE"))
            .bind(lock.row_key())
            .fetch_optional(&mut **tx)
            .await
            .map_err(database)?
            .ok_or(StoreError::Corrupt)?;
        if owner(&row, lock)? != session.xid().as_bytes() {
            return Err(StoreError::Corrupt);
        }
    }
    Ok(locks)
}

/// 参数为原事务及已校验分支；释放自身声明，最后一个同全局声明删除后才释放行锁。
pub(crate) async fn release(
    tx: &mut Transaction<'_, MySql>,
    session: &BranchSession,
) -> Result<(), StoreError> {
    for lock in verify(tx, session).await? {
        let key = lock.row_key();
        let deleted = sqlx::query(
            "DELETE FROM seata_rs_tc_lock_claim_v1 WHERE row_key=? AND branch_id=? AND owner_xid=?",
        )
        .bind(&key)
        .bind(session.branch_id())
        .bind(session.xid().as_bytes())
        .execute(&mut **tx)
        .await
        .map_err(database)?;
        if deleted.rows_affected() != 1 {
            return Err(StoreError::Corrupt);
        }
        let foreign: i64 = sqlx::query_scalar(
            "SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1 WHERE row_key=? AND owner_xid<>?",
        )
        .bind(&key)
        .bind(session.xid().as_bytes())
        .fetch_one(&mut **tx)
        .await
        .map_err(database)?;
        if foreign != 0 {
            return Err(StoreError::Corrupt);
        }
        let count: i64 =
            sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1 WHERE row_key=?")
                .bind(&key)
                .fetch_one(&mut **tx)
                .await
                .map_err(database)?;
        if count == 0 {
            let deleted =
                sqlx::query("DELETE FROM seata_rs_tc_row_lock_v1 WHERE row_key=? AND owner_xid=?")
                    .bind(&key)
                    .bind(session.xid().as_bytes())
                    .execute(&mut **tx)
                    .await
                    .map_err(database)?;
            if deleted.rows_affected() != 1 {
                return Err(StoreError::Corrupt);
            }
        }
    }
    Ok(())
}

impl LockManager for MySqlTransactionStore {
    async fn is_lockable(
        &self,
        xid: &str,
        resource_id: Option<&str>,
        lock_key: Option<&str>,
    ) -> Result<bool, StoreError> {
        transaction_id(xid)?;
        let locks = RowLock::parse(resource_id, lock_key)?;
        tokio::time::timeout(Duration::from_secs(20), async {
            for lock in locks {
                if let Some(row) = sqlx::query(SELECT_ROW)
                    .bind(lock.row_key())
                    .fetch_optional(self.pool())
                    .await
                    .map_err(database)?
                {
                    if owner(&row, &lock)? != xid.as_bytes() {
                        return Ok(false);
                    }
                }
            }
            Ok(true)
        })
        .await
        .map_err(|_| StoreError::Database)?
    }
}
