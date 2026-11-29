use super::my_sql_insert_key_plan::MySqlInsertKeyPlan;
use crate::{
    exec::StatementCallback, mysql_image_reader::MySqlImageReader, DbError, MySqlStatementResult,
};
use seata_at::{SqlRecognizer, SqlType, SqlUndoLog};
use seata_datasource::{Field, FieldValue, ImageError, TableMeta, TableRecords};
use sqlx::{MySql, Transaction};

/// 由原 RR 读视图发现批量生成主键，不推算编号；异常可见行导致失败关闭。
/// 对应 Java: org.apache.seata.rm.datasource.exec.mysql.MySQLInsertExecutor 的批量键职责；Rust 实际快照读取扩展。
pub(crate) struct MySqlGeneratedInsertExecutor;
impl MySqlGeneratedInsertExecutor {
    /// 参数为原事务、已验证表、原语句/参数、行数及已赋值显式键；返回原回执及完整 INSERT Undo。
    pub(crate) async fn execute(
        tx: &mut Transaction<'static, MySql>,
        table: TableMeta,
        sql: &SqlRecognizer,
        parameters: &[FieldValue],
        rows: usize,
        explicit: Vec<Vec<FieldValue>>,
    ) -> Result<(MySqlStatementResult, SqlUndoLog), DbError> {
        if !(2..=1024).contains(&rows) || explicit.len() >= rows {
            return Err(DbError::Input {
                reason: "bounded generated INSERT plan required",
            });
        }
        let isolation: String = sqlx::query_scalar("SELECT @@SESSION.transaction_isolation")
            .fetch_one(&mut **tx)
            .await
            .map_err(|e| DbError::driver("generated INSERT isolation", e))?;
        if isolation != "REPEATABLE-READ" {
            return Err(DbError::Unsupported {
                feature: "generated batch requires original REPEATABLE-READ",
            });
        }
        let column = table.primary_key_columns().next().ok_or(DbError::Input {
            reason: "generated primary metadata",
        })?;
        let key = TableMeta::quote_identifier(column.name())?;
        let name = TableMeta::quote_identifier(table.name())?;
        // 在原 INSERT 前固定普通 RR 读视图；锁定读不能代替此步骤。
        sqlx::query(&format!("SELECT {key} FROM {name} LIMIT 1"))
            .fetch_optional(&mut **tx)
            .await
            .map_err(|e| DbError::driver("pin generated INSERT read view", e))?;
        let result = StatementCallback::execute(tx, sql, parameters).await?;
        if result.rows_affected() != rows as u64 {
            return Err(DbError::Input {
                reason: "generated INSERT original affected rows differ",
            });
        }
        let first = MySqlInsertKeyPlan::first_key(result, &table)?;
        // 普通读只见原快照及本事务写入；1025 探测不允许把额外键静默截成预期数量。
        let query = format!("SELECT {key} FROM {name} WHERE {key} >= ? ORDER BY {key} LIMIT 1025 FOR UPDATE");
        let found = sqlx::query_with(
            &query,
            MySqlImageReader::arguments(std::slice::from_ref(&first))?,
        )
        .fetch_all(&mut **tx)
        .await
        .map_err(|e| DbError::driver("discover generated INSERT keys", e))?;
        if found.len() > 1024 {
            return Err(ImageError::Budget {
                limit: "1024 generated INSERT keys",
            }
            .into());
        }
        let mut keys = explicit;
        for row in &found {
            let value = MySqlImageReader::decode(row, 0, column)?;
            Field::new(column, value.clone())?;
            let key = vec![value];
            if !keys.contains(&key) {
                keys.push(key);
            }
        }
        if keys.len() != rows || !keys.contains(&vec![first]) {
            return Err(DbError::Input {
                reason: "generated INSERT row ownership is ambiguous",
            });
        }
        // 新行由原 INSERT 持有排他锁；再按全部实际键读取既有有界、锁定的完整镜像。
        let after = MySqlImageReader::read_keys(tx, &table, &keys).await?;
        if after.rows().len() != rows {
            return Err(DbError::Input {
                reason: "generated INSERT complete image differs",
            });
        }
        Ok((
            result,
            SqlUndoLog::new(SqlType::Insert, TableRecords::new(table), after)?,
        ))
    }
}
