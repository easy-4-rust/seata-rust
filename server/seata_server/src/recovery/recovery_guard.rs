use crate::StoreError;
use sha2::{Digest, Sha256};
use sqlx::{Connection, MySqlConnection, MySqlPool};
use std::time::Duration;

/// MySQL 会话级独占保护，取消时关闭连接，不把仍持命名锁的连接归还池。
/// 对应 Java: org.apache.seata.server.session.GlobalSession 的恢复互斥职责；Rust 跨进程实现。
pub(crate) struct RecoveryGuard {
    connection: MySqlConnection,
    name: String,
}

impl RecoveryGuard {
    /// 参数为原数据库池与 XID；返回独占保护或已被占用，不等待另一恢复器。
    pub(crate) async fn acquire(pool: &MySqlPool, xid: &str) -> Result<Option<Self>, StoreError> {
        tokio::time::timeout(Duration::from_secs(10), async {
            // 保护使用单独的物理连接，避免占满元数据池后等待自身归还连接。
            // 继承调用者连接选项中的数据库、认证和 TLS；不借用池内会话初始化状态。
            let options = pool.connect_options();
            let mut connection = MySqlConnection::connect_with(options.as_ref())
                .await
                .map_err(|_| StoreError::Database)?;
            let database: Option<String> = sqlx::query_scalar("SELECT DATABASE()")
                .fetch_one(&mut connection)
                .await
                .map_err(|_| StoreError::Database)?;
            let database = database.ok_or(StoreError::Invalid)?;
            let mut hash = Sha256::new();
            hash.update(b"seata-rs-recovery-v1");
            for field in [database.as_str(), xid] {
                hash.update((field.len() as u64).to_be_bytes());
                hash.update(field.as_bytes());
            }
            let name = format!("{:x}", hash.finalize());
            let acquired: Option<i64> = sqlx::query_scalar("SELECT GET_LOCK(?,0)")
                .bind(&name)
                .fetch_one(&mut connection)
                .await
                .map_err(|_| StoreError::Database)?;
            match acquired {
                Some(1) => Ok(Some(Self { connection, name })),
                Some(0) => Ok(None),
                _ => Err(StoreError::Database),
            }
        })
        .await
        .map_err(|_| StoreError::Database)?
    }

    /// 无参数；验证原连接仍持有保护，失败时禁止继续出站或持久状态推进。
    pub(crate) async fn check(&mut self) -> Result<(), StoreError> {
        let held: Option<i64> = tokio::time::timeout(
            Duration::from_secs(10),
            sqlx::query_scalar("SELECT IS_USED_LOCK(?)=CONNECTION_ID()")
                .bind(&self.name)
                .fetch_one(&mut self.connection),
        )
        .await
        .map_err(|_| StoreError::Database)?
        .map_err(|_| StoreError::Database)?;
        if held != Some(1) {
            return Err(StoreError::Database);
        }
        Ok(())
    }

    /// 无参数；尽力释放原保护后关闭专属连接，关闭失败也不归还任何池。
    pub(crate) async fn release(mut self) {
        let _ = tokio::time::timeout(
            Duration::from_secs(3),
            sqlx::query("SELECT RELEASE_LOCK(?)")
                .bind(&self.name)
                .execute(&mut self.connection),
        )
        .await;
        let _ = self.connection.close().await;
    }
}
