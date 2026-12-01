//! 原子 AT 分支登记和真实数据库全局行锁竞争。
#![allow(clippy::unwrap_used)]
use seata_protocol::{BranchStatus, BranchType, GlobalStatus};
use seata_server::{
    BranchSession, GlobalSession, LockManager, MySqlTransactionStore, StoreCommand, StoreError,
    TransactionStore,
};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};

fn global(id: i64) -> GlobalSession {
    GlobalSession::new(
        format!("127.0.0.1:8091:{id}"),
        id,
        GlobalStatus::Begin,
        1000,
        id,
    )
    .unwrap()
}
fn branch(id: i64, parent: i64, keys: &str) -> BranchSession {
    BranchSession::new(
        format!("127.0.0.1:8091:{parent}"),
        parent,
        id,
        BranchType::At,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some("resource-one".into()),
        Some(keys.into()),
        None,
        None,
    )
    .unwrap()
}

#[tokio::test]
#[ignore = "requires an exclusively owned MySQL schema"]
async fn atomic_at_registration_rejects_foreign_global_row_owner() {
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(
            std::env::var("SEATA_TC_STORE_MYSQL_PORT")
                .unwrap()
                .parse()
                .unwrap(),
        )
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
    for id in [1001, 1002] {
        store
            .apply(
                &format!("lock-global-{id}"),
                StoreCommand::CreateGlobal(global(id)),
            )
            .await
            .unwrap();
    }
    store
        .apply(
            "lock-owner-one",
            StoreCommand::SaveBranch {
                session: branch(10011, 1001, "account:1"),
                expected_revision: 1,
            },
        )
        .await
        .unwrap();
    let refused = store
        .apply(
            "lock-owner-two",
            StoreCommand::SaveBranch {
                session: branch(10021, 1002, "account:0,1"),
                expected_revision: 1,
            },
        )
        .await;
    assert!(
        refused.is_err(),
        "different globals must not both own account:1"
    );
    assert_eq!(refused, Err(StoreError::LockConflict));
    assert_eq!(store.receipt("lock-owner-two").await.unwrap(), None);
    assert!(store
        .load_branches("127.0.0.1:8091:1002")
        .await
        .unwrap()
        .is_empty());
    assert_eq!(
        store
            .load_global("127.0.0.1:8091:1002")
            .await
            .unwrap()
            .unwrap()
            .1,
        1
    );
    let other = "127.0.0.1:8091:1002";
    let first = "127.0.0.1:8091:1001";
    assert!(store
        .is_lockable(other, Some("resource-one"), Some("account:0"))
        .await
        .unwrap());
    assert!(!store
        .is_lockable(other, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    assert!(store
        .is_lockable(first, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    assert!(store
        .is_lockable(other, Some("resource-two"), Some("account:1"))
        .await
        .unwrap());
    for key in [
        "account:2;broken",
        "account:2;;other:3",
        "account:2,,3",
        ":1",
        "account:",
    ] {
        assert_eq!(
            store
                .is_lockable(other, Some("resource-one"), Some(key))
                .await,
            Err(StoreError::Invalid)
        );
    }
    let malformed = branch(10022, 1002, "account:2;broken");
    assert_eq!(
        store
            .apply(
                "malformed-locks",
                StoreCommand::SaveBranch {
                    session: malformed,
                    expected_revision: 1
                }
            )
            .await,
        Err(StoreError::Invalid)
    );
    assert_eq!(store.receipt("malformed-locks").await.unwrap(), None);
    assert!(store
        .is_lockable(other, Some("resource-one"), Some("account:2"))
        .await
        .unwrap());
    assert_eq!(
        store
            .apply(
                "same-global-reentrant",
                StoreCommand::SaveBranch {
                    session: branch(10012, 1001, "account:1,1;account:1"),
                    expected_revision: 2
                }
            )
            .await
            .unwrap(),
        3
    );
    let counts: (i64, i64) = sqlx::query_as("SELECT (SELECT COUNT(*) FROM seata_rs_tc_row_lock_v1),(SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1)").fetch_one(&pool).await.unwrap();
    assert_eq!(counts, (1, 2));
    sqlx::query("DELETE FROM seata_rs_tc_lock_claim_v1 WHERE branch_id=10012")
        .execute(&pool)
        .await
        .unwrap();
    assert_eq!(
        store
            .apply(
                "missing-claim-update",
                StoreCommand::SaveBranch {
                    session: branch(10012, 1001, "account:1,1;account:1"),
                    expected_revision: 3
                }
            )
            .await,
        Err(StoreError::Corrupt)
    );
    assert_eq!(store.receipt("missing-claim-update").await.unwrap(), None);
    sqlx::query("INSERT INTO seata_rs_tc_lock_claim_v1(row_key,branch_id,owner_xid) SELECT row_key,10012,owner_xid FROM seata_rs_tc_row_lock_v1").execute(&pool).await.unwrap();
    assert_eq!(
        store
            .apply(
                "wrong-owner-release",
                StoreCommand::RemoveBranch {
                    xid: other.into(),
                    branch_id: 10012,
                    expected_revision: 1
                }
            )
            .await,
        Err(StoreError::IdentityConflict)
    );
    assert_eq!(store.receipt("wrong-owner-release").await.unwrap(), None);
    store
        .apply(
            "release-first-claim",
            StoreCommand::RemoveBranch {
                xid: first.into(),
                branch_id: 10011,
                expected_revision: 3,
            },
        )
        .await
        .unwrap();
    assert!(!store
        .is_lockable(other, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    let reopened_pool = MySqlPoolOptions::new()
        .max_connections(3)
        .connect_with(options)
        .await
        .unwrap();
    let reopened = MySqlTransactionStore::new(reopened_pool.clone());
    assert!(!reopened
        .is_lockable(other, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    assert_eq!(
        reopened.load_branches(first).await.unwrap(),
        vec![branch(10012, 1001, "account:1,1;account:1")]
    );
    // 改写原载荷后不得以“更新”或“释放”自动修复；锁和原声明必须保持。
    sqlx::query(
        "UPDATE seata_rs_tc_branch_v1 SET payload=CONCAT(payload,X'20') WHERE branch_id=10012",
    )
    .execute(&pool)
    .await
    .unwrap();
    assert_eq!(
        store
            .apply(
                "corrupt-release",
                StoreCommand::RemoveBranch {
                    xid: first.into(),
                    branch_id: 10012,
                    expected_revision: 4
                }
            )
            .await,
        Err(StoreError::Corrupt)
    );
    assert!(!store
        .is_lockable(other, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    sqlx::query("UPDATE seata_rs_tc_branch_v1 SET payload=LEFT(payload,OCTET_LENGTH(payload)-1) WHERE branch_id=10012").execute(&pool).await.unwrap();
    // 索引身份被改写也拒绝，恢复原字节后同一分支继续完成。
    sqlx::query("UPDATE seata_rs_tc_row_lock_v1 SET primary_key=X'39'")
        .execute(&pool)
        .await
        .unwrap();
    assert_eq!(
        store
            .is_lockable(other, Some("resource-one"), Some("account:1"))
            .await,
        Err(StoreError::Corrupt)
    );
    sqlx::query("UPDATE seata_rs_tc_row_lock_v1 SET primary_key=X'31'")
        .execute(&pool)
        .await
        .unwrap();
    store
        .apply(
            "release-last-claim",
            StoreCommand::RemoveBranch {
                xid: first.into(),
                branch_id: 10012,
                expected_revision: 4,
            },
        )
        .await
        .unwrap();
    assert!(store
        .is_lockable(other, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    // 孤儿声明必须阻止全局删除；不能借删除抹掉审计身份。
    sqlx::query("INSERT INTO seata_rs_tc_lock_claim_v1(row_key,branch_id,owner_xid) VALUES(REPEAT(X'00',32),87654,'127.0.0.1:8091:1001')").execute(&pool).await.unwrap();
    assert_eq!(
        store
            .apply(
                "orphan-claim-delete",
                StoreCommand::RemoveGlobal {
                    xid: first.into(),
                    expected_revision: 5
                }
            )
            .await,
        Err(StoreError::Corrupt)
    );
    assert_eq!(store.receipt("orphan-claim-delete").await.unwrap(), None);
    sqlx::query("DELETE FROM seata_rs_tc_lock_claim_v1 WHERE branch_id=87654")
        .execute(&pool)
        .await
        .unwrap();
    store
        .apply(
            "delete-released-global",
            StoreCommand::RemoveGlobal {
                xid: first.into(),
                expected_revision: 5,
            },
        )
        .await
        .unwrap();
    // 原冲突操作没有回执，锁释放后可由 TC 使用原命令再次仲裁。
    assert_eq!(
        store
            .apply(
                "lock-owner-two",
                StoreCommand::SaveBranch {
                    session: branch(10021, 1002, "account:0,1"),
                    expected_revision: 1
                }
            )
            .await
            .unwrap(),
        2
    );
    assert_eq!(
        store
            .apply(
                "lock-owner-two",
                StoreCommand::SaveBranch {
                    session: branch(10021, 1002, "account:0,1"),
                    expected_revision: 1
                }
            )
            .await
            .unwrap(),
        2
    );
    assert!(!reopened
        .is_lockable(first, Some("resource-one"), Some("account:1"))
        .await
        .unwrap());
    let resource_two = BranchSession::new(
        other.into(),
        1002,
        10023,
        BranchType::At,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some("resource-two".into()),
        Some("account:1".into()),
        None,
        None,
    )
    .unwrap();
    store
        .apply(
            "separate-resource",
            StoreCommand::SaveBranch {
                session: resource_two,
                expected_revision: 2,
            },
        )
        .await
        .unwrap();
    // 真正并发竞争同一新行；失败者不得留下分支、回执或部分锁。
    for id in [2001, 2002] {
        store
            .apply(
                &format!("race-global-{id}"),
                StoreCommand::CreateGlobal(global(id)),
            )
            .await
            .unwrap();
    }
    let (a, b) = tokio::join!(
        store.apply(
            "race-a",
            StoreCommand::SaveBranch {
                session: branch(20011, 2001, "race:1"),
                expected_revision: 1
            }
        ),
        reopened.apply(
            "race-b",
            StoreCommand::SaveBranch {
                session: branch(20021, 2002, "race:1"),
                expected_revision: 1
            }
        )
    );
    assert_eq!(usize::from(a.is_ok()) + usize::from(b.is_ok()), 1);
    let (loser, op) = if a.is_err() {
        (2001, "race-a")
    } else {
        (2002, "race-b")
    };
    assert!(store
        .load_branches(&format!("127.0.0.1:8091:{loser}"))
        .await
        .unwrap()
        .is_empty());
    assert_eq!(store.receipt(op).await.unwrap(), None);
    assert_eq!(
        store
            .load_global(&format!("127.0.0.1:8091:{loser}"))
            .await
            .unwrap()
            .unwrap()
            .1,
        1
    );
    reopened_pool.close().await;
    pool.close().await;
    println!("TC_AT_GLOBAL_ROW_LOCK_ATOMIC_COMPETITION_VERIFIED");
}
