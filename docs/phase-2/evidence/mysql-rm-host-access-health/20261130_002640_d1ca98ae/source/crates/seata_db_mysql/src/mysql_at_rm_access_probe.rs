use crate::{
    cache::MySqlTableMetaReader, mysql::MySqlUndoLogManager,
    mysql_resource_binding::MySqlResourceBinding, rm_branch_store::RmBranchStore, DbError,
    MySqlAtAccessPlan, MySqlDataSource,
};
use seata_at::MySqlJdbcProfile;
use seata_datasource::TableMeta;
use sqlx::{Connection, Executor, MySql, Transaction};
use std::time::Duration;
use tokio::time::{timeout_at, Instant};

/// 独占租约中的真实权限准备与元数据采样；不执行准备的业务 DML。
/// 对应 Java: 无直接对象；DataSourceProxy 部署健康的 Rust 有界扩展。
pub(crate) struct MySqlAtRmAccessProbe;
impl MySqlAtRmAccessProbe {
    /// 参数为原源、固定 JDBC、已校验清单及期限；返回整体成功或静态阶段错误。
    pub(crate) async fn verify(
        source: &MySqlDataSource,
        profile: MySqlJdbcProfile,
        plan: &MySqlAtAccessPlan,
        duration: Duration,
    ) -> Result<(), DbError> {
        let deadline = Instant::now() + duration;
        let result = timeout_at(deadline, async {
            let mut connection = source
                .control_pool()
                .acquire()
                .await
                .map_err(|e| DbError::acquisition("AT access acquire", e))?;
            connection.close_on_drop();
            // 首次准备前清空旧缓存；采样租约每次物理关闭，撤权后不能沿用旧成功。
            connection
                .clear_cached_statements()
                .await
                .map_err(|e| DbError::driver("AT access statement cache", e))?;
            let mut tx = Transaction::begin(connection, None)
                .await
                .map_err(|e| DbError::driver("AT access begin", e))?;
            let result = Self::check(source, profile, plan, &mut tx).await;
            let rollback = tx
                .rollback()
                .await
                .map_err(|e| DbError::driver("AT access rollback", e));
            result.and(rollback)
        })
        .await
        .map_err(|_| DbError::Deadline {
            operation: "AT RM access",
        })?;
        if Instant::now() >= deadline {
            return Err(DbError::Deadline {
                operation: "AT RM access",
            });
        }
        result
    }
    async fn check(
        source: &MySqlDataSource,
        profile: MySqlJdbcProfile,
        plan: &MySqlAtAccessPlan,
        tx: &mut Transaction<'static, MySql>,
    ) -> Result<(), DbError> {
        let identity: (String, String) = sqlx::query_as("SELECT @@server_uuid,DATABASE()")
            .fetch_one(&mut **tx)
            .await
            .map_err(|e| DbError::driver("AT access identity", e))?;
        if identity.0.as_str() != source.server_uuid.as_ref() || identity.1 != source.database() {
            return Err(DbError::Unsupported {
                feature: "AT access requires the original physical MySQL schema",
            });
        }
        MySqlResourceBinding::lock_verified(tx, &source.resource_id()?, Some(profile), true)
            .await?;
        if source.registration_checks.java_tc_mysql_lock_collation {
            crate::java_tc_mysql_lock_collation::JavaTcMysqlLockCollation::verify(tx, &[]).await?;
        }
        let schema = RmBranchStore::validate_table(
            tx,
            &source.control_pool().connect_options(),
            source.database(),
        )
        .await?;
        if schema != crate::recovery_schema::RecoverySchema::UndoChecksum {
            return Err(DbError::Unsupported {
                feature: "AT access requires the Undo checksum recovery schema",
            });
        }
        MySqlUndoLogManager::validate_table(tx, source.database()).await?;
        for sql in [
            "SELECT * FROM undo_log LIMIT 0",
            "INSERT INTO undo_log SELECT * FROM undo_log WHERE 0",
            "DELETE FROM undo_log WHERE 0",
            "SELECT * FROM seata_rs_at_branch_v1 LIMIT 0",
            "INSERT INTO seata_rs_at_branch_v1 SELECT * FROM seata_rs_at_branch_v1 WHERE 0",
            "UPDATE seata_rs_at_branch_v1 SET phase=phase,terminal=terminal,commit_authorized=commit_authorized,commit_terminal=commit_terminal,modified_at=modified_at WHERE 0",
        ] { Self::prepare(tx,sql).await?; }
        for name in plan.tables() {
            let table = MySqlTableMetaReader::fetch(tx, source.database(), name).await?;
            crate::current_table_constraints::CurrentTableConstraints::verify(
                tx,
                &source.control_pool().connect_options(),
                source.database(),
                name,
            )
            .await?;
            let quoted = TableMeta::quote_identifier(table.name())?;
            for sql in [
                format!("SELECT * FROM {quoted} LIMIT 0"),
                format!("INSERT INTO {quoted} SELECT * FROM {quoted} WHERE 0"),
                format!("DELETE FROM {quoted} WHERE 0"),
            ] {
                Self::prepare(tx, &sql).await?;
            }
            let updates = table
                .columns()
                .iter()
                .filter(|c| c.primary_key_ordinal().is_none())
                .map(|c| TableMeta::quote_identifier(c.name()).map(|name| format!("{name}={name}")))
                .collect::<Result<Vec<_>, _>>()?;
            if !updates.is_empty() {
                Self::prepare(
                    tx,
                    &format!("UPDATE {quoted} SET {} WHERE 0", updates.join(",")),
                )
                .await?;
            }
        }
        Ok(())
    }
    async fn prepare(tx: &mut Transaction<'static, MySql>, sql: &str) -> Result<(), DbError> {
        // 仅发 COM_STMT_PREPARE；不发布 Statement 或 execute/commit 能力。
        crate::mysql_image_reader::MySqlImageReader::sql_budget(sql)?;
        (&mut **tx)
            .prepare(sql)
            .await
            .map_err(|e| DbError::driver("AT access prepare", e))?;
        Ok(())
    }
}
