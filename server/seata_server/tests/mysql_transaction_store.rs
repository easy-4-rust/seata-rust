//! 固定自有 MySQL 的真实 TC 会话、版本冲突及重开验收。
#![allow(clippy::unwrap_used)]
use seata_protocol::{BranchStatus, BranchType, GlobalStatus};
use seata_server::{
    BranchSession, GlobalSession, MySqlTransactionStore, SessionCondition, StoreCommand,
    StoreError, TransactionStore,
};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};

fn global(id: i64, status: GlobalStatus, time: i64) -> GlobalSession {
    GlobalSession::new(format!("127.0.0.1:8091:{id}"), id, status, 1000, time)
        .unwrap()
        .with_application(
            None,
            Some(String::new()),
            Some("事务🌱".into()),
            Some("{\"精度\":1.23000000000000000001}".into()),
        )
        .unwrap()
}

#[tokio::test]
#[ignore = "requires an exclusively owned empty MySQL schema"]
async fn durable_sessions_conditions_receipts_and_conflicts() {
    let port: u16 = std::env::var("SEATA_TC_STORE_MYSQL_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(port)
        .username("root")
        .password(&std::env::var("SEATA_TC_STORE_PASSWORD").unwrap())
        .database("tc_store")
        .ssl_mode(MySqlSslMode::Disabled);
    let pool = MySqlPoolOptions::new()
        .max_connections(8)
        .connect_with(options.clone())
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/001_session_store.sql"))
        .execute(&pool)
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/002_global_locks.sql"))
        .execute(&pool)
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/003_retry_schedule.sql"))
        .execute(&pool)
        .await
        .unwrap();
    let store = MySqlTransactionStore::new(pool.clone());
    let first = global(1, GlobalStatus::Begin, 100);
    assert_eq!(
        store
            .apply("create-one", StoreCommand::CreateGlobal(first.clone()))
            .await
            .unwrap(),
        1
    );
    assert_eq!(
        store
            .apply("create-one", StoreCommand::CreateGlobal(first.clone()))
            .await
            .unwrap(),
        1
    );
    assert_eq!(
        store.load_global(first.xid()).await.unwrap(),
        Some((first.clone(), 1))
    );
    assert!(matches!(
        store
            .apply(
                "create-one",
                StoreCommand::CreateGlobal(global(1, GlobalStatus::Committed, 100))
            )
            .await,
        Err(StoreError::OperationConflict)
    ));
    let branch = BranchSession::new(
        first.xid().into(),
        1,
        99,
        BranchType::Tcc,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some("资源🌱".into()),
        None,
        Some(String::new()),
        Some(String::new()),
    )
    .unwrap();
    assert_eq!(
        store
            .apply(
                "branch-one",
                StoreCommand::SaveBranch {
                    session: branch.clone(),
                    expected_revision: 1
                }
            )
            .await
            .unwrap(),
        2
    );
    assert_eq!(
        store.load_branches(first.xid()).await.unwrap(),
        vec![branch.clone()]
    );
    let changed = global(1, GlobalStatus::Committing, 100);
    let a = store.apply(
        "concurrent-a",
        StoreCommand::UpdateGlobal {
            session: changed.clone(),
            expected_revision: 2,
        },
    );
    let b = store.apply(
        "concurrent-b",
        StoreCommand::UpdateGlobal {
            session: changed.clone(),
            expected_revision: 2,
        },
    );
    let (a, b) = tokio::join!(a, b);
    assert_eq!(usize::from(a.is_ok()) + usize::from(b.is_ok()), 1);
    assert!(matches!(
        a.as_ref().err().or(b.as_ref().err()),
        Some(StoreError::RevisionConflict)
    ));
    assert_eq!(
        store.load_global(first.xid()).await.unwrap(),
        Some((changed.clone(), 3))
    );
    let foreign = BranchSession::new(
        first.xid().into(),
        1,
        99,
        BranchType::Xa,
        BranchStatus::Registered,
    )
    .unwrap();
    assert!(matches!(
        store
            .apply(
                "change-identity",
                StoreCommand::SaveBranch {
                    session: foreign,
                    expected_revision: 3
                }
            )
            .await,
        Err(StoreError::IdentityConflict)
    ));
    assert_eq!(store.load_global(first.xid()).await.unwrap().unwrap().1, 3);
    assert!(matches!(
        store
            .apply(
                "remove-with-branch",
                StoreCommand::RemoveGlobal {
                    xid: first.xid().into(),
                    expected_revision: 3
                }
            )
            .await,
        Err(StoreError::BranchesRemain)
    ));
    for (id, status, time) in [
        (2, GlobalStatus::Committed, 101),
        (3, GlobalStatus::RollbackRetrying, 200),
        (4, GlobalStatus::StopRollbackOrRollbackRetry, 50),
        (5, GlobalStatus::Begin, 300),
    ] {
        store
            .apply(
                &format!("create-{id}"),
                StoreCommand::CreateGlobal(global(id, status, time)),
            )
            .await
            .unwrap();
    }
    let condition = SessionCondition::new(10)
        .unwrap()
        .with_statuses(vec![GlobalStatus::Begin, GlobalStatus::RollbackRetrying])
        .older_than(400, 100)
        .unwrap();
    let found = store.find_globals(&condition).await.unwrap();
    assert_eq!(
        found
            .iter()
            .map(|r| r.0.transaction_id())
            .collect::<Vec<_>>(),
        vec![3]
    );
    let mismatch = SessionCondition::new(10)
        .unwrap()
        .with_xid(first.xid().into())
        .unwrap()
        .with_transaction_id(3)
        .unwrap();
    assert!(store.find_globals(&mismatch).await.unwrap().is_empty());
    let empty = SessionCondition::new(10).unwrap().with_statuses(vec![]);
    assert!(store.find_globals(&empty).await.unwrap().is_empty());
    let recovered = store.recover_pending(10).await.unwrap();
    assert_eq!(
        recovered
            .iter()
            .map(|r| r.0.transaction_id())
            .collect::<Vec<_>>(),
        vec![1, 3, 5]
    );
    let page = store
        .find_globals(&SessionCondition::new(1).unwrap().with_statuses(vec![
            GlobalStatus::Begin,
            GlobalStatus::Committing,
            GlobalStatus::RollbackRetrying,
        ]))
        .await
        .unwrap();
    assert_eq!(
        page.iter()
            .map(|r| r.0.transaction_id())
            .collect::<Vec<_>>(),
        vec![1]
    );
    let page2 = store
        .find_globals(
            &SessionCondition::new(1)
                .unwrap()
                .with_statuses(vec![
                    GlobalStatus::Begin,
                    GlobalStatus::Committing,
                    GlobalStatus::RollbackRetrying,
                ])
                .after(100, 1)
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(
        page2
            .iter()
            .map(|r| r.0.transaction_id())
            .collect::<Vec<_>>(),
        vec![3]
    );
    let reopened = MySqlTransactionStore::new(
        MySqlPoolOptions::new()
            .max_connections(2)
            .connect_with(options)
            .await
            .unwrap(),
    );
    assert_eq!(
        reopened.load_global(first.xid()).await.unwrap(),
        Some((changed, 3))
    );
    assert_eq!(
        reopened.load_branches(first.xid()).await.unwrap(),
        vec![branch]
    );
    sqlx::query(
        "UPDATE seata_rs_tc_global_v1 SET payload=CONCAT(payload, X'20') WHERE transaction_id=3",
    )
    .execute(&pool)
    .await
    .unwrap();
    assert!(matches!(
        reopened.load_global("127.0.0.1:8091:3").await,
        Err(StoreError::Corrupt)
    ));
    assert!(matches!(
        reopened
            .apply(
                "repair-without-proof",
                StoreCommand::UpdateGlobal {
                    session: global(3, GlobalStatus::Committed, 200),
                    expected_revision: 1
                }
            )
            .await,
        Err(StoreError::Corrupt)
    ));
    assert_eq!(
        reopened.receipt("repair-without-proof").await.unwrap(),
        None
    );
    sqlx::query("UPDATE seata_rs_tc_global_v1 SET payload=LEFT(payload,OCTET_LENGTH(payload)-1) WHERE transaction_id=3").execute(&pool).await.unwrap();
    assert_eq!(
        reopened.load_global("127.0.0.1:8091:3").await.unwrap(),
        Some((global(3, GlobalStatus::RollbackRetrying, 200), 1))
    );
    assert_eq!(
        store
            .apply(
                "remove-branch",
                StoreCommand::RemoveBranch {
                    xid: first.xid().into(),
                    branch_id: 99,
                    expected_revision: 3
                }
            )
            .await
            .unwrap(),
        4
    );
    assert_eq!(
        store
            .apply(
                "remove-global",
                StoreCommand::RemoveGlobal {
                    xid: first.xid().into(),
                    expected_revision: 4
                }
            )
            .await
            .unwrap(),
        5
    );
    assert!(store.load_global(first.xid()).await.unwrap().is_none());
    assert_eq!(
        store
            .apply("create-one", StoreCommand::CreateGlobal(first.clone()))
            .await
            .unwrap(),
        1
    );
    assert!(matches!(
        store
            .apply("reuse-xid", StoreCommand::CreateGlobal(first))
            .await,
        Err(StoreError::RevisionConflict)
    ));
    assert_eq!(store.receipt("remove-global").await.unwrap(), Some(5));
    println!("TC_STORE_DURABLE_CONDITIONS_REPLAY_CONCURRENCY_TOMBSTONE_VERIFIED");
}
