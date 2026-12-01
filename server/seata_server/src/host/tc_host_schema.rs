use crate::TcHostError;
use sha2::{Digest, Sha256};
use sqlx::{mysql::MySqlConnectOptions, Connection, MySqlConnection, MySqlPool, Row};
/// 新宿主数据库的显式初始化与迁移指纹，不为旧库自动补造编号或任务。
/// 对应 Java: Server 数据库部署职责；格式及互斥为 Rust 扩展。
pub(super) struct TcHostSchema;
const DDL: [&str; 4] = [
    include_str!("../../migrations/001_session_store.sql"),
    include_str!("../../migrations/002_global_locks.sql"),
    include_str!("../../migrations/003_retry_schedule.sql"),
    include_str!("../../migrations/004_tc_ids.sql"),
];
impl TcHostSchema {
    fn digest() -> Vec<u8> {
        let mut hash = Sha256::new();
        hash.update(b"seata-rust.tc-host-schema.v1");
        for ddl in DDL {
            hash.update((ddl.len() as u64).to_be_bytes());
            hash.update(ddl.as_bytes());
        }
        hash.finalize().to_vec()
    }
    pub(super) async fn migrate(options: &MySqlConnectOptions) -> Result<(), TcHostError> {
        let mut connection = MySqlConnection::connect_with(options)
            .await
            .map_err(|_| TcHostError::Database)?;
        let result = Self::install(&mut connection).await;
        connection
            .close()
            .await
            .map_err(|_| TcHostError::Database)?;
        result
    }
    async fn install(connection: &mut MySqlConnection) -> Result<(), TcHostError> {
        let database: String = sqlx::query_scalar("SELECT DATABASE()")
            .fetch_one(&mut *connection)
            .await
            .map_err(|_| TcHostError::Database)?;
        let name = format!("tc-host-init-{:x}", Sha256::digest(database.as_bytes()));
        let locked: Option<i64> = sqlx::query_scalar("SELECT CAST(GET_LOCK(?,0) AS SIGNED)")
            .bind(&name[..64])
            .fetch_one(&mut *connection)
            .await
            .map_err(|_| TcHostError::Database)?;
        if locked != Some(1) {
            return Err(TcHostError::Schema);
        }
        let tables: i64 = sqlx::query_scalar(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()",
        )
        .fetch_one(&mut *connection)
        .await
        .map_err(|_| TcHostError::Database)?;
        if tables != 0 {
            return Err(TcHostError::Schema);
        }
        // MySQL DDL 不可事务回滚，失败保留部分现场，后续非空检查阻止自动重试。
        for ddl in DDL {
            sqlx::raw_sql(ddl)
                .execute(&mut *connection)
                .await
                .map_err(|_| TcHostError::Database)?;
        }
        sqlx::raw_sql("CREATE TABLE seata_rs_tc_host_schema_v1 (singleton TINYINT PRIMARY KEY, version INT NOT NULL, migration_digest BINARY(32) NOT NULL) ENGINE=InnoDB").execute(&mut *connection).await.map_err(|_|TcHostError::Database)?;
        sqlx::query("INSERT INTO seata_rs_tc_host_schema_v1 VALUES(1,1,?)")
            .bind(Self::digest())
            .execute(&mut *connection)
            .await
            .map_err(|_| TcHostError::Database)?;
        Ok(())
    }
    pub(super) async fn verify(pool: &MySqlPool) -> Result<(), TcHostError> {
        let row = sqlx::query(
            "SELECT version,migration_digest FROM seata_rs_tc_host_schema_v1 WHERE singleton=1",
        )
        .fetch_optional(pool)
        .await
        .map_err(|_| TcHostError::Schema)?
        .ok_or(TcHostError::Schema)?;
        if row
            .try_get::<i32, _>("version")
            .map_err(|_| TcHostError::Schema)?
            != 1
            || row
                .try_get::<Vec<u8>, _>("migration_digest")
                .map_err(|_| TcHostError::Schema)?
                != Self::digest()
        {
            return Err(TcHostError::Schema);
        }
        let count:i64=sqlx::query_scalar("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND engine='InnoDB' AND table_name IN ('seata_rs_tc_host_schema_v1','seata_rs_tc_revision_v1','seata_rs_tc_global_v1','seata_rs_tc_branch_v1','seata_rs_tc_receipt_v1','seata_rs_tc_row_lock_v1','seata_rs_tc_lock_claim_v1','seata_rs_tc_retry_v1','seata_rs_tc_id_v1','seata_rs_tc_id_receipt_v1')").fetch_one(pool).await.map_err(|_|TcHostError::Database)?;
        if count != 10 {
            return Err(TcHostError::Schema);
        }
        let next: Option<i64> =
            sqlx::query_scalar("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
                .fetch_optional(pool)
                .await
                .map_err(|_| TcHostError::Schema)?;
        if !next.is_some_and(|value| value > 0 && value < i64::MAX) {
            return Err(TcHostError::Schema);
        }
        Ok(())
    }
}
