use crate::{mysql_xa_branch_store::MySqlXaBranchStore, DbError, MySqlDataSource};
use sqlx::{Connection, Executor, MySql, Row, Transaction};
use std::time::Duration;
use tokio::time::{timeout_at, Instant};

/// 独占租约中的 XA 二阶段权限采样，只准备固定 DML，不执行或授予原生结束权限。
/// 对应 Java: 无直接对象；DataSourceProxyXA 部署健康的 Rust 有界扩展。
pub(crate) struct MySqlXaRmAccessProbe;
impl MySqlXaRmAccessProbe {
    /// 参数为原数据源和整体期限；返回绑定/直接恢复授权/控制列权限检查结果。
    pub(crate) async fn verify(
        source: &MySqlDataSource,
        duration: Duration,
    ) -> Result<(), DbError> {
        if !(Duration::from_millis(100)..=Duration::from_secs(30)).contains(&duration) {
            return Err(DbError::Invalid {
                reason: "XA access duration budget",
            });
        }
        let deadline = Instant::now() + duration;
        let result = timeout_at(deadline, async {
            let mut tx = MySqlXaBranchStore::begin(source).await?;
            // 原租约退出即退休；首次准备前清空旧缓存，不能用撤权前的成功准备证明新权限。
            let checked = async {
                (*tx)
                    .clear_cached_statements()
                    .await
                    .map_err(|e| DbError::driver("XA access statement cache", e))?;
                Self::check(source, &mut tx).await
            }
            .await;
            let rollback = tx
                .rollback()
                .await
                .map_err(|e| DbError::driver("XA access rollback", e));
            checked.and(rollback)
        })
        .await
        .map_err(|_| DbError::Deadline {
            operation: "XA RM access",
        })?;
        if Instant::now() >= deadline {
            return Err(DbError::Deadline {
                operation: "XA RM access",
            });
        }
        result
    }

    async fn check(
        source: &MySqlDataSource,
        tx: &mut Transaction<'static, MySql>,
    ) -> Result<(), DbError> {
        let (uuid, database, detached): (String, Option<String>, i64) = sqlx::query_as(
            "SELECT @@server_uuid,DATABASE(),CAST(@@session.xa_detach_on_prepare AS SIGNED)",
        )
        .fetch_one(&mut **tx)
        .await
        .map_err(|e| DbError::driver("XA access identity", e))?;
        if uuid != source.server_uuid.as_ref() || database.as_deref() != Some(source.database()) {
            return Err(DbError::RecoveryConflict);
        }
        if detached != 1 {
            return Err(DbError::Unsupported {
                feature: "XA detached preparation required",
            });
        }
        for table in [
            MySqlXaBranchStore::TABLE,
            crate::mysql_xa_commit_witness::MySqlXaCommitWitness::TABLE,
            crate::mysql_xa_prepare_evidence::MySqlXaPrepareEvidence::TABLE,
            crate::mysql_xa_session_fence::MySqlXaSessionFence::ENROLLMENT,
            crate::mysql_xa_session_fence::MySqlXaSessionFence::GUARD,
        ] {
            MySqlXaBranchStore::validate_table(tx, source, table).await?;
        }
        let rows = sqlx::query("SHOW GRANTS")
            .fetch_all(&mut **tx)
            .await
            .map_err(|e| DbError::driver("XA access grants", e))?;
        let mut recovery = false;
        for row in rows {
            let grant: String = row
                .try_get(0)
                .map_err(|e| DbError::driver("XA access grant decode", e))?;
            if grant.starts_with("REVOKE ") {
                return Err(DbError::Unsupported {
                    feature: "XA access partial grant revocation",
                });
            }
            if let Some((privileges, scope)) = grant
                .strip_prefix("GRANT ")
                .and_then(|g| g.split_once(" ON "))
            {
                recovery |= scope
                    .split_once(" TO ")
                    .is_some_and(|(scope, _)| scope == "*.*")
                    && privileges
                        .split(',')
                        .any(|name| name.trim() == "XA_RECOVER_ADMIN");
            }
        }
        if !recovery {
            return Err(DbError::Unsupported {
                feature: "XA access requires direct XA_RECOVER_ADMIN",
            });
        }
        for sql in [
            "INSERT INTO seata_rs_xa_branch_v1(xid,branch_id,resource_id,application_data,server_uuid,schema_version,phase,completed) VALUES(?,?,?,?,?,?,?,?)",
            "UPDATE seata_rs_xa_branch_v1 SET phase=?,completed=? WHERE xid=? AND branch_id=?",
            "INSERT INTO seata_rs_xa_session_guard_v1(xid,branch_id,resource_id,application_data,server_uuid,schema_version,phase,completed) VALUES(?,?,?,?,?,?,?,?)",
            "UPDATE seata_rs_xa_prepare_evidence_v1 SET phase=? WHERE xid=? AND branch_id=? AND phase=? AND completed=?",
        ] {
            // 仅发送 COM_STMT_PREPARE，Statement 不离开该租约，也不执行任何准备的 DML。
            crate::mysql_image_reader::MySqlImageReader::sql_budget(sql)?;
            (&mut **tx).prepare(sql).await.map_err(|e| DbError::driver("XA access prepare", e))?;
        }
        Ok(())
    }
}
