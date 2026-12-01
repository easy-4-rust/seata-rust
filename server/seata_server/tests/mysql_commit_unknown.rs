//! 原 MySQL 持久 COMMIT 的真实 OK 丢失；原操作凭据协调，不重写会话。
#![allow(clippy::unwrap_used)]
use seata_protocol::GlobalStatus;
use seata_server::{
    GlobalSession, MySqlTransactionStore, StoreCommand, StoreError, TransactionStore,
};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::time::Duration;
#[path = "support/commit_ack_proxy.rs"]
mod commit_ack_proxy;

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and actual COMMIT response barrier"]
async fn lost_commit_ack_reconciles_original_receipt_without_second_write() {
    let port: u16 = std::env::var("SEATA_TC_STORE_MYSQL_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let password = std::env::var("SEATA_TC_STORE_PASSWORD").unwrap();
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(port)
        .username("root")
        .password(&password)
        .database("tc_store")
        .ssl_mode(MySqlSslMode::Disabled);
    let direct = MySqlPoolOptions::new()
        .max_connections(2)
        .connect_with(options.clone())
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/001_session_store.sql"))
        .execute(&direct)
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/002_global_locks.sql"))
        .execute(&direct)
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/003_retry_schedule.sql"))
        .execute(&direct)
        .await
        .unwrap();
    let proxy = commit_ack_proxy::CommitAckProxy::start(port).await;
    let through = MySqlPoolOptions::new()
        .max_connections(1)
        .connect_with(options.port(proxy.address.port()))
        .await
        .unwrap();
    let store = MySqlTransactionStore::new(through.clone());
    let original = GlobalSession::new(
        "127.0.0.1:8091:900".into(),
        900,
        GlobalStatus::Begin,
        1000,
        500,
    )
    .unwrap();
    let command = StoreCommand::CreateGlobal(original.clone());
    let task = tokio::spawn(async move { store.apply("lost-ack-original", command).await });
    tokio::time::timeout(Duration::from_secs(10), proxy.durable)
        .await
        .unwrap()
        .unwrap();
    let reopened = MySqlTransactionStore::new(direct.clone());
    assert_eq!(
        reopened.receipt("lost-ack-original").await.unwrap(),
        Some(1)
    );
    assert_eq!(
        reopened.load_global(original.xid()).await.unwrap(),
        Some((original.clone(), 1))
    );
    assert!(!task.is_finished());
    proxy.cut.send(()).unwrap();
    proxy.task.await.unwrap();
    let result = tokio::time::timeout(Duration::from_secs(10), task)
        .await
        .unwrap()
        .unwrap();
    assert_eq!(result, Err(StoreError::CommitUnknown));
    assert_eq!(
        reopened
            .apply(
                "lost-ack-original",
                StoreCommand::CreateGlobal(original.clone())
            )
            .await
            .unwrap(),
        1
    );
    let count:i64=sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_receipt_v1 WHERE operation_id=X'6c6f73742d61636b2d6f726967696e616c'").fetch_one(&direct).await.unwrap();
    assert_eq!(count, 1);
    assert_eq!(
        reopened.load_global(original.xid()).await.unwrap(),
        Some((original, 1))
    );
    through.close().await;
    direct.close().await;
    println!("TC_STORE_ACTUAL_DURABLE_COMMIT_ACK_LOST_ORIGINAL_RECEIPT_RECONCILED");
}
