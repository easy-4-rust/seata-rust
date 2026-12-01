//! TC 恢复阶段封闭后的真实数据库登记边界。
#![allow(clippy::unwrap_used)]
use seata_protocol::protocol::RpcMessage;
use seata_protocol::transaction::{BranchCommitResponse, BranchRollbackResponse};
use seata_protocol::{BranchStatus, BranchType, GlobalStatus};
use seata_protocol::{Message, ResultCode};
use seata_server::{
    BranchSession, GlobalSession, LockManager, MySqlTransactionStore, NativeBranchInvoker,
    RecoveryEngine, RecoveryError, RecoveryOutcome, StoreCommand, StoreError, TransactionStore,
};
use seata_transport::TcpConnection;
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{sync::Arc, time::Duration};
use tokio::{
    io::AsyncReadExt,
    net::{TcpListener, TcpStream},
};
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
#[allow(dead_code)]
mod peer;

fn xid(id: i64) -> String {
    format!("127.0.0.1:8091:{id}")
}
fn participant(parent: i64, id: i64, status: BranchStatus) -> BranchSession {
    BranchSession::new(xid(parent), parent, id, BranchType::At, status)
        .unwrap()
        .with_context(
            None,
            Some("recovery-resource".into()),
            Some(format!("account:{id}")),
            Some("rm-recovery".into()),
            Some("原上下文🌱".into()),
        )
        .unwrap()
}
async fn prepare(
    store: &MySqlTransactionStore,
    id: i64,
    phase: GlobalStatus,
    branches: &[(i64, BranchStatus)],
) {
    let global = GlobalSession::new(xid(id), id, GlobalStatus::Begin, 1000, id).unwrap();
    let mut revision = store
        .apply(
            &format!("prepare-{id}"),
            StoreCommand::CreateGlobal(global.clone()),
        )
        .await
        .unwrap();
    for (branch, status) in branches {
        revision = store
            .apply(
                &format!("register-{branch}"),
                StoreCommand::SaveBranch {
                    session: participant(id, *branch, *status),
                    expected_revision: revision,
                },
            )
            .await
            .unwrap();
    }
    store
        .apply(
            &format!("decision-{id}"),
            StoreCommand::UpdateGlobal {
                session: global.with_status(phase),
                expected_revision: revision,
            },
        )
        .await
        .unwrap();
}
async fn wire() -> (TcpConnection, TcpStream) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let connection = TcpConnection::connect(listener.local_addr().unwrap(), peer::config(8))
        .await
        .unwrap();
    (connection, listener.accept().await.unwrap().0)
}
fn invoker(connection: &TcpConnection) -> NativeBranchInvoker {
    NativeBranchInvoker::new(
        connection.handle(),
        "rm-recovery".into(),
        "recovery-resource".into(),
        BranchType::At,
        Duration::from_secs(2),
    )
    .unwrap()
}
async fn answer(
    stream: &mut TcpStream,
    frame: RpcMessage,
    commit: bool,
    id: i64,
    result: ResultCode,
    status: BranchStatus,
    bad_identity: bool,
) {
    let (original_xid, branch, data) = match frame.body.unwrap() {
        Message::BranchCommitRequest(request) if commit => {
            assert_eq!(request.branch_type, BranchType::At);
            assert_eq!(request.resource_id, "recovery-resource");
            (request.xid, request.branch_id, request.application_data)
        }
        Message::BranchRollbackRequest(request) if !commit => {
            assert_eq!(request.branch_type, BranchType::At);
            assert_eq!(request.resource_id, "recovery-resource");
            (request.xid, request.branch_id, request.application_data)
        }
        _ => panic!("wrong original callback direction"),
    };
    assert_eq!(branch, id);
    assert_eq!(original_xid, xid(id / 10));
    assert_eq!(data.as_deref(), Some("原上下文🌱"));
    let mut prefix = peer::success();
    prefix.result_code = result;
    if result == ResultCode::Failed {
        prefix.msg = Some("owned negative fixture".into());
    }
    let returned_xid = Some(if bad_identity {
        xid(9999)
    } else {
        original_xid
    });
    let body = if commit {
        Message::BranchCommitResponse(BranchCommitResponse {
            response: prefix,
            xid: returned_xid,
            branch_id: id,
            branch_status: status,
        })
    } else {
        Message::BranchRollbackResponse(BranchRollbackResponse {
            response: prefix,
            xid: returned_xid,
            branch_id: id,
            branch_status: status,
        })
    };
    peer::write(stream, peer::reply(frame.id, body)).await;
}
async fn silent(stream: &mut TcpStream) {
    assert!(
        tokio::time::timeout(Duration::from_millis(80), stream.read_u8())
            .await
            .is_err(),
        "must not send a callback"
    );
}

#[tokio::test]
#[ignore = "requires an exclusively owned MySQL schema"]
async fn persisted_phase_two_recovery_refuses_late_branch_registration() {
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
    let global = GlobalSession::new(
        "127.0.0.1:8091:3001".into(),
        3001,
        GlobalStatus::Committing,
        1000,
        100,
    )
    .unwrap();
    store
        .apply("recover-global", StoreCommand::CreateGlobal(global))
        .await
        .unwrap();
    let late = BranchSession::new(
        "127.0.0.1:8091:3001".into(),
        3001,
        30011,
        BranchType::At,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some("recovery-resource".into()),
        Some("account:1".into()),
        Some("rm-recovery".into()),
        None,
    )
    .unwrap();
    assert!(
        store
            .apply(
                "late-registration",
                StoreCommand::SaveBranch {
                    session: late,
                    expected_revision: 1
                }
            )
            .await
            .is_err(),
        "phase two must not accept a new participant"
    );
    assert_eq!(store.receipt("late-registration").await.unwrap(), None);
    assert!(store
        .load_branches("127.0.0.1:8091:3001")
        .await
        .unwrap()
        .is_empty());
    // 用真实数据库屏障重现旧重复 INSERT 共享锁再升级的 1213，避免仅凭错误猜测。
    let mut left = pool.begin().await.unwrap();
    let mut right = pool.begin().await.unwrap();
    for transaction in [&mut left, &mut right] {
        let error=sqlx::query("INSERT INTO seata_rs_tc_revision_v1(xid,transaction_id,revision) VALUES('127.0.0.1:8091:3001',3001,0)").execute(&mut **transaction).await.unwrap_err();
        assert_eq!(
            error
                .as_database_error()
                .unwrap()
                .try_downcast_ref::<sqlx::mysql::MySqlDatabaseError>()
                .unwrap()
                .number(),
            1062
        );
    }
    let (a, b) = tokio::join!(
        sqlx::query(
            "SELECT revision FROM seata_rs_tc_revision_v1 WHERE transaction_id=3001 FOR UPDATE"
        )
        .fetch_one(&mut *left),
        sqlx::query(
            "SELECT revision FROM seata_rs_tc_revision_v1 WHERE transaction_id=3001 FOR UPDATE"
        )
        .fetch_one(&mut *right)
    );
    let number = a
        .err()
        .or(b.err())
        .unwrap()
        .as_database_error()
        .unwrap()
        .try_downcast_ref::<sqlx::mysql::MySqlDatabaseError>()
        .unwrap()
        .number();
    assert_eq!(number, 1213);
    let _ = left.rollback().await;
    let _ = right.rollback().await;
    println!("TC_ORIGINAL_DUPLICATE_SHARED_LOCK_UPGRADE_1213_REPRODUCED");
    // 原生 TCP 证明提交正序、回滚逆序，原身份及上下文字节不变。
    for (id, phase, commit, order, terminal) in [
        (
            3101,
            GlobalStatus::Committing,
            true,
            vec![31011, 31012],
            GlobalStatus::Committed,
        ),
        (
            3102,
            GlobalStatus::Rollbacking,
            false,
            vec![31022, 31021],
            GlobalStatus::Rollbacked,
        ),
    ] {
        prepare(
            &store,
            id,
            phase,
            &[
                (id * 10 + 1, BranchStatus::Registered),
                (id * 10 + 2, BranchStatus::Registered),
            ],
        )
        .await;
        let (connection, mut socket) = wire().await;
        let task = tokio::spawn(async move {
            for branch in order {
                let request = peer::read(&mut socket).await;
                answer(
                    &mut socket,
                    request,
                    commit,
                    branch,
                    ResultCode::Success,
                    if commit {
                        BranchStatus::PhaseTwoCommitted
                    } else {
                        BranchStatus::PhaseTwoRollbacked
                    },
                    false,
                )
                .await;
            }
            socket
        });
        let engine =
            RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2))
                .unwrap();
        assert_eq!(
            engine.recover(&xid(id)).await.unwrap(),
            RecoveryOutcome::Completed(terminal)
        );
        let mut socket = task.await.unwrap();
        silent(&mut socket).await;
        assert!(store.load_branches(&xid(id)).await.unwrap().is_empty());
        assert_eq!(
            store
                .load_global(&xid(id))
                .await
                .unwrap()
                .unwrap()
                .0
                .status(),
            terminal
        );
        assert!(store
            .is_lockable(
                "127.0.0.1:8091:3999",
                Some("recovery-resource"),
                Some(&format!("account:{}", id * 10 + 1))
            )
            .await
            .unwrap());
        connection.shutdown().await.unwrap();
    }
    // Failed 前缀即使附带成功状态也不能删除分支；独立新池/新引擎继续原超时回滚。
    prepare(
        &store,
        3103,
        GlobalStatus::TimeoutRollbacking,
        &[(31031, BranchStatus::Registered)],
    )
    .await;
    let (connection, mut socket) = wire().await;
    let task = tokio::spawn(async move {
        let request = peer::read(&mut socket).await;
        answer(
            &mut socket,
            request,
            false,
            31031,
            ResultCode::Failed,
            BranchStatus::PhaseTwoRollbacked,
            false,
        )
        .await;
        socket
    });
    let engine =
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2)).unwrap();
    assert_eq!(
        engine.recover(&xid(3103)).await.unwrap(),
        RecoveryOutcome::Retrying(GlobalStatus::TimeoutRollbackRetrying)
    );
    let _socket = task.await.unwrap();
    assert_eq!(
        store.load_branches(&xid(3103)).await.unwrap()[0].status(),
        BranchStatus::PhaseTwoRollbackFailedRetryable
    );
    assert!(!store
        .is_lockable(&xid(3999), Some("recovery-resource"), Some("account:31031"))
        .await
        .unwrap());
    connection.shutdown().await.unwrap();
    let reopened_pool = MySqlPoolOptions::new()
        .max_connections(1)
        .acquire_timeout(Duration::from_millis(150))
        .connect_with(options)
        .await
        .unwrap();
    let reopened = MySqlTransactionStore::new(reopened_pool.clone());
    let (connection, mut socket) = wire().await;
    let task = tokio::spawn(async move {
        let request = peer::read(&mut socket).await;
        answer(
            &mut socket,
            request,
            false,
            31031,
            ResultCode::Success,
            BranchStatus::PhaseTwoRollbacked,
            false,
        )
        .await;
        socket
    });
    assert_eq!(
        RecoveryEngine::new(
            reopened.clone(),
            invoker(&connection),
            Duration::from_secs(2)
        )
        .unwrap()
        .recover(&xid(3103))
        .await
        .unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::TimeoutRollbacked)
    );
    let _socket = task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 错 XID 的成功响应保留现场；重试仍使用同一原分支身份。
    prepare(
        &store,
        3104,
        GlobalStatus::Committing,
        &[(31041, BranchStatus::Registered)],
    )
    .await;
    let (connection, mut socket) = wire().await;
    let task = tokio::spawn(async move {
        for bad in [true, false] {
            let request = peer::read(&mut socket).await;
            answer(
                &mut socket,
                request,
                true,
                31041,
                ResultCode::Success,
                BranchStatus::PhaseTwoCommitted,
                bad,
            )
            .await;
        }
        socket
    });
    let engine =
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2)).unwrap();
    assert_eq!(
        engine.recover(&xid(3104)).await.unwrap(),
        RecoveryOutcome::Retrying(GlobalStatus::CommitRetrying)
    );
    assert_eq!(store.load_branches(&xid(3104)).await.unwrap().len(), 1);
    assert_eq!(
        engine.recover(&xid(3104)).await.unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::Committed)
    );
    let _socket = task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 不可重试失败持久化并保留锁；再次恢复不出站。
    prepare(
        &store,
        3105,
        GlobalStatus::Rollbacking,
        &[(31051, BranchStatus::Registered)],
    )
    .await;
    let (connection, mut socket) = wire().await;
    let task = tokio::spawn(async move {
        let request = peer::read(&mut socket).await;
        answer(
            &mut socket,
            request,
            false,
            31051,
            ResultCode::Success,
            BranchStatus::PhaseTwoRollbackFailedUnretryable,
            false,
        )
        .await;
        socket
    });
    let engine =
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2)).unwrap();
    assert_eq!(
        engine.recover(&xid(3105)).await.unwrap(),
        RecoveryOutcome::Failed(GlobalStatus::RollbackFailed)
    );
    assert_eq!(
        engine.recover(&xid(3105)).await.unwrap(),
        RecoveryOutcome::Idle(GlobalStatus::RollbackFailed)
    );
    let mut socket = task.await.unwrap();
    silent(&mut socket).await;
    assert!(!store
        .is_lockable(&xid(3999), Some("recovery-resource"), Some("account:31051"))
        .await
        .unwrap());
    connection.shutdown().await.unwrap();
    // 完成标记、停止分支、Begin 和全局停止均不重复回调。
    let (connection, mut socket) = wire().await;
    let engine =
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2)).unwrap();
    prepare(
        &store,
        3106,
        GlobalStatus::Committing,
        &[(31061, BranchStatus::PhaseTwoCommitted)],
    )
    .await;
    assert_eq!(
        engine.recover(&xid(3106)).await.unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::Committed)
    );
    prepare(
        &store,
        3107,
        GlobalStatus::RollbackRetrying,
        &[(31071, BranchStatus::StopRetry)],
    )
    .await;
    assert_eq!(
        engine.recover(&xid(3107)).await.unwrap(),
        RecoveryOutcome::Stopped(GlobalStatus::RollbackRetrying)
    );
    prepare(
        &store,
        3109,
        GlobalStatus::Begin,
        &[(31091, BranchStatus::Registered)],
    )
    .await;
    assert_eq!(
        engine.recover(&xid(3109)).await.unwrap(),
        RecoveryOutcome::Idle(GlobalStatus::Begin)
    );
    prepare(
        &store,
        3110,
        GlobalStatus::StopCommitOrCommitRetry,
        &[(31101, BranchStatus::Registered)],
    )
    .await;
    assert_eq!(
        engine.recover(&xid(3110)).await.unwrap(),
        RecoveryOutcome::Idle(GlobalStatus::StopCommitOrCommitRetry)
    );
    silent(&mut socket).await;
    connection.shutdown().await.unwrap();
    // 真正同时运行的两个恢复器：持久保护排他，取消关闭专属连接后可用原身份恢复。
    prepare(
        &store,
        3108,
        GlobalStatus::Rollbacking,
        &[(31081, BranchStatus::Registered)],
    )
    .await;
    let (connection, mut socket) = wire().await;
    let (observed_tx, observed_rx) = tokio::sync::oneshot::channel();
    let task = tokio::spawn(async move {
        let original = peer::read(&mut socket).await;
        match original.body.unwrap() {
            Message::BranchRollbackRequest(request) => assert_eq!(request.branch_id, 31081),
            _ => panic!("wrong canceled callback"),
        }
        observed_tx.send(()).unwrap();
        let request = peer::read(&mut socket).await;
        answer(
            &mut socket,
            request,
            false,
            31081,
            ResultCode::Success,
            BranchStatus::PhaseTwoRollbacked,
            false,
        )
        .await;
        socket
    });
    let first = Arc::new(
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2)).unwrap(),
    );
    let engine = first.clone();
    let recovering = tokio::spawn(async move { engine.recover(&xid(3108)).await });
    tokio::time::timeout(Duration::from_secs(2), observed_rx)
        .await
        .unwrap()
        .unwrap();
    let second = RecoveryEngine::new(
        reopened.clone(),
        invoker(&connection),
        Duration::from_secs(2),
    )
    .unwrap();
    assert_eq!(
        second.recover(&xid(3108)).await.unwrap(),
        RecoveryOutcome::Busy
    );
    recovering.abort();
    assert!(recovering.await.unwrap_err().is_cancelled());
    let outcome = tokio::time::timeout(Duration::from_secs(3), async {
        loop {
            let result = second.recover(&xid(3108)).await.unwrap();
            if result != RecoveryOutcome::Busy {
                break result;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap();
    assert_eq!(
        outcome,
        RecoveryOutcome::Completed(GlobalStatus::Rollbacked)
    );
    let _socket = task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 真正的丢响应超过外层期限后保留原身份；下一次二阶段仍使用相同分支。
    prepare(
        &store,
        3111,
        GlobalStatus::Committing,
        &[(31111, BranchStatus::Registered)],
    )
    .await;
    let (connection, mut socket) = wire().await;
    let task = tokio::spawn(async move {
        let original = peer::read(&mut socket).await;
        match original.body.unwrap() {
            Message::BranchCommitRequest(request) => assert_eq!(request.branch_id, 31111),
            _ => panic!("wrong timed out callback"),
        }
        let request = peer::read(&mut socket).await;
        answer(
            &mut socket,
            request,
            true,
            31111,
            ResultCode::Success,
            BranchStatus::PhaseTwoCommitted,
            false,
        )
        .await;
        socket
    });
    let engine = RecoveryEngine::new(
        store.clone(),
        invoker(&connection),
        Duration::from_millis(40),
    )
    .unwrap();
    assert_eq!(
        engine.recover(&xid(3111)).await.unwrap(),
        RecoveryOutcome::Retrying(GlobalStatus::CommitRetrying)
    );
    assert_eq!(store.load_branches(&xid(3111)).await.unwrap().len(), 1);
    assert!(!store
        .is_lockable(&xid(3999), Some("recovery-resource"), Some("account:31111"))
        .await
        .unwrap());
    assert_eq!(
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2))
            .unwrap()
            .recover(&xid(3111))
            .await
            .unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::Committed)
    );
    let _socket = task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 回调在途时外部推进了版本，旧恢复器不得覆盖新的停止决议。
    prepare(
        &store,
        3112,
        GlobalStatus::Rollbacking,
        &[(31121, BranchStatus::Registered)],
    )
    .await;
    let (connection, mut socket) = wire().await;
    let (observed_tx, observed_rx) = tokio::sync::oneshot::channel();
    let (release_tx, release_rx) = tokio::sync::oneshot::channel();
    let task = tokio::spawn(async move {
        let request = peer::read(&mut socket).await;
        observed_tx.send(()).unwrap();
        release_rx.await.unwrap();
        answer(
            &mut socket,
            request,
            false,
            31121,
            ResultCode::Success,
            BranchStatus::PhaseTwoRollbacked,
            false,
        )
        .await;
        socket
    });
    let engine = Arc::new(
        RecoveryEngine::new(store.clone(), invoker(&connection), Duration::from_secs(2)).unwrap(),
    );
    let first = engine.clone();
    let recovering = tokio::spawn(async move { first.recover(&xid(3112)).await });
    observed_rx.await.unwrap();
    let (session, revision) = store.load_global(&xid(3112)).await.unwrap().unwrap();
    store
        .apply(
            "stop-during-callback",
            StoreCommand::UpdateGlobal {
                session: session.with_status(GlobalStatus::StopRollbackOrRollbackRetry),
                expected_revision: revision,
            },
        )
        .await
        .unwrap();
    release_tx.send(()).unwrap();
    assert_eq!(
        recovering.await.unwrap(),
        Err(RecoveryError::Store(StoreError::RevisionConflict))
    );
    assert_eq!(
        engine.recover(&xid(3112)).await.unwrap(),
        RecoveryOutcome::Idle(GlobalStatus::StopRollbackOrRollbackRetry)
    );
    assert_eq!(
        store.load_branches(&xid(3112)).await.unwrap()[0].status(),
        BranchStatus::Registered
    );
    let mut socket = task.await.unwrap();
    silent(&mut socket).await;
    connection.shutdown().await.unwrap();
    reopened_pool.close().await;
    pool.close().await;
    println!("TC_RECOVERY_PHASE_FREEZE_VERIFIED");
    println!("TC_RECOVERY_NATIVE_ORDER_REOPEN_RETRY_FAILURE_CANCEL_LOCKS_VERIFIED");
}
