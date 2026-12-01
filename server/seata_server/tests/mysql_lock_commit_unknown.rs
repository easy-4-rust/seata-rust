//! 原 MySQL 持久 COMMIT 的真实 OK 丢失；原操作凭据协调，不重写会话。
#![allow(clippy::unwrap_used)]
use seata_protocol::{BranchStatus, BranchType, GlobalStatus};
use seata_server::{
    BranchSession, GlobalSession, LockManager, MySqlTransactionStore, StoreCommand, StoreError,
    TransactionStore,
};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::time::Duration;
#[path = "support/commit_ack_proxy.rs"]
mod commit_ack_proxy;

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and actual COMMIT response barrier"]
async fn at_registration_commit_ack_loss_keeps_locks_branch_and_receipt_atomic() {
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
        "127.0.0.1:8091:901".into(),
        901,
        GlobalStatus::Begin,
        1000,
        500,
    )
    .unwrap();
    let reopened = MySqlTransactionStore::new(direct.clone());
    reopened
        .apply(
            "at-lost-ack-global",
            StoreCommand::CreateGlobal(original.clone()),
        )
        .await
        .unwrap();
    let registered = BranchSession::new(
        original.xid().into(),
        901,
        9011,
        BranchType::At,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some("ack-resource".into()),
        Some("account:1,2".into()),
        None,
        None,
    )
    .unwrap();
    let command = StoreCommand::SaveBranch {
        session: registered.clone(),
        expected_revision: 1,
    };
    let task = tokio::spawn(async move { store.apply("at-lost-ack-original", command).await });
    tokio::time::timeout(Duration::from_secs(10), proxy.durable)
        .await
        .unwrap()
        .unwrap();
    let reopened = MySqlTransactionStore::new(direct.clone());
    assert_eq!(
        reopened.receipt("at-lost-ack-original").await.unwrap(),
        Some(2)
    );
    assert_eq!(
        reopened.load_global(original.xid()).await.unwrap(),
        Some((original.clone(), 2))
    );
    assert_eq!(
        reopened.load_branches(original.xid()).await.unwrap(),
        vec![registered.clone()]
    );
    assert!(!reopened
        .is_lockable(
            "127.0.0.1:8091:902",
            Some("ack-resource"),
            Some("account:1,2")
        )
        .await
        .unwrap());
    let counts: (i64,i64) = sqlx::query_as("SELECT (SELECT COUNT(*) FROM seata_rs_tc_row_lock_v1 WHERE owner_xid='127.0.0.1:8091:901'),(SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1 WHERE branch_id=9011)").fetch_one(&direct).await.unwrap();
    assert_eq!(counts, (2, 2));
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
                "at-lost-ack-original",
                StoreCommand::SaveBranch {
                    session: registered.clone(),
                    expected_revision: 1
                }
            )
            .await
            .unwrap(),
        2
    );
    let count: i64 = sqlx::query_scalar(
        "SELECT COUNT(*) FROM seata_rs_tc_receipt_v1 WHERE operation_id='at-lost-ack-original'",
    )
    .fetch_one(&direct)
    .await
    .unwrap();
    assert_eq!(count, 1);
    assert_eq!(
        reopened.load_global(original.xid()).await.unwrap(),
        Some((original, 2))
    );
    through.close().await;
    direct.close().await;
    println!("TC_AT_LOCK_BRANCH_RECEIPT_ACTUAL_COMMIT_ACK_LOST_RECONCILED");
}
