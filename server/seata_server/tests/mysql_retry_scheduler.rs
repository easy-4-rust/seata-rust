//! 持久调度的真实数据库与原生 TCP 验收。
#![allow(clippy::unwrap_used)]
use seata_protocol::transaction::{BranchCommitResponse, BranchRollbackResponse};
use seata_protocol::{BranchStatus, BranchType, GlobalStatus, Message, ResultCode};
use seata_server::RetryPolicy;
use seata_server::{
    BranchSession, GlobalSession, MySqlTransactionStore, NativeBranchInvoker, RecoveryOutcome,
    RetryScheduler, ScheduledResult, StoreCommand, StoreError, TimeoutManager, TransactionStore,
};
use seata_transport::TcpConnection;
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{sync::Arc, time::Duration};
use tokio::{
    io::AsyncReadExt,
    net::{TcpListener, TcpStream},
    sync::{oneshot, watch},
};
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
#[allow(dead_code)]
mod peer;

fn xid(id: i64) -> String {
    format!("127.0.0.1:8091:{id}")
}
async fn prepare(
    store: &MySqlTransactionStore,
    id: i64,
    phase: GlobalStatus,
    begin: i64,
    timeout: i32,
    status: BranchStatus,
) -> GlobalSession {
    let session = GlobalSession::new(xid(id), id, GlobalStatus::Begin, timeout, begin).unwrap();
    store
        .apply(
            &format!("begin-{id}"),
            StoreCommand::CreateGlobal(session.clone()),
        )
        .await
        .unwrap();
    let branch = BranchSession::new(xid(id), id, id * 10 + 1, BranchType::At, status)
        .unwrap()
        .with_context(
            None,
            Some("schedule-resource".into()),
            Some(format!("account:{}", id * 10 + 1)),
            Some("rm-scheduler".into()),
            Some("调度上下文🌱".into()),
        )
        .unwrap();
    store
        .apply(
            &format!("branch-{id}"),
            StoreCommand::SaveBranch {
                session: branch,
                expected_revision: 1,
            },
        )
        .await
        .unwrap();
    if phase != GlobalStatus::Begin {
        store
            .apply(
                &format!("decision-{id}"),
                StoreCommand::UpdateGlobal {
                    session: session.clone().with_status(phase),
                    expected_revision: 2,
                },
            )
            .await
            .unwrap();
    }
    session
}
async fn wire() -> (TcpConnection, TcpStream) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let connection = TcpConnection::connect(listener.local_addr().unwrap(), peer::config(8))
        .await
        .unwrap();
    (connection, listener.accept().await.unwrap().0)
}
fn make_scheduler(
    store: MySqlTransactionStore,
    connection: &TcpConnection,
    policy: RetryPolicy,
) -> RetryScheduler<NativeBranchInvoker> {
    let invoker = NativeBranchInvoker::new(
        connection.handle(),
        "rm-scheduler".into(),
        "schedule-resource".into(),
        BranchType::At,
        Duration::from_secs(2),
    )
    .unwrap();
    RetryScheduler::new(store, invoker, policy, Duration::from_secs(2)).unwrap()
}
async fn answer(
    socket: &mut TcpStream,
    frame: seata_protocol::protocol::RpcMessage,
    id: i64,
    commit: bool,
    success: bool,
) {
    let (original, branch, data) = match frame.body.unwrap() {
        Message::BranchCommitRequest(request) if commit => {
            assert_eq!(request.resource_id, "schedule-resource");
            (request.xid, request.branch_id, request.application_data)
        }
        Message::BranchRollbackRequest(request) if !commit => {
            assert_eq!(request.resource_id, "schedule-resource");
            (request.xid, request.branch_id, request.application_data)
        }
        _ => panic!("wrong scheduled callback direction"),
    };
    assert_eq!(original, xid(id));
    assert_eq!(branch, id * 10 + 1);
    assert_eq!(data.as_deref(), Some("调度上下文🌱"));
    let status = match (commit, success) {
        (true, true) => BranchStatus::PhaseTwoCommitted,
        (true, false) => BranchStatus::PhaseTwoCommitFailedRetryable,
        (false, true) => BranchStatus::PhaseTwoRollbacked,
        (false, false) => BranchStatus::PhaseTwoRollbackFailedRetryable,
    };
    let prefix = peer::success();
    assert_eq!(prefix.result_code, ResultCode::Success);
    let body = if commit {
        Message::BranchCommitResponse(BranchCommitResponse {
            response: prefix,
            xid: Some(original),
            branch_id: branch,
            branch_status: status,
        })
    } else {
        Message::BranchRollbackResponse(BranchRollbackResponse {
            response: prefix,
            xid: Some(original),
            branch_id: branch,
            branch_status: status,
        })
    };
    peer::write(socket, peer::reply(frame.id, body)).await;
}
async fn silent(socket: &mut TcpStream) {
    assert!(
        tokio::time::timeout(Duration::from_millis(60), socket.read_u8())
            .await
            .is_err()
    );
}

#[test]
fn durable_retry_policy_caps_attempt_backoff() {
    let policy = RetryPolicy::new(100, 1000, 3, 2, 16, 100).unwrap();
    assert_eq!(policy.delay_ms(1).unwrap(), 100);
    assert_eq!(policy.delay_ms(2).unwrap(), 200);
    assert_eq!(policy.delay_ms(8).unwrap(), 1000);
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and native callback sockets"]
async fn durable_timeout_retry_restart_budget_cancel_and_background_stop() {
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
    for ddl in [
        include_str!("../migrations/001_session_store.sql"),
        include_str!("../migrations/002_global_locks.sql"),
        include_str!("../migrations/003_retry_schedule.sql"),
    ] {
        sqlx::raw_sql(ddl).execute(&pool).await.unwrap();
    }
    let store = MySqlTransactionStore::new(pool.clone());
    let policy = RetryPolicy::new(100, 1000, 2, 2, 2, 20).unwrap();
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    prepare(
        &store,
        4001,
        GlobalStatus::Begin,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    let task = scheduler.task(&xid(4001)).await.unwrap().unwrap();
    assert!(task.is_timeout());
    assert_eq!(task.next_attempt_ms(), 1101);
    assert_eq!(task.revision(), 2);
    assert!(scheduler.run_once_at(1100).await.unwrap().is_empty());
    silent(&mut socket).await;
    let peer_task = tokio::spawn(async move {
        let frame = peer::read(&mut socket).await;
        answer(&mut socket, frame, 4001, false, true).await;
        socket
    });
    let result = scheduler.run_once_at(1101).await.unwrap();
    assert!(result.iter().any(|result|matches!(result,ScheduledResult::TimeoutMarked{xid:original,revision:3} if original==&xid(4001))));
    assert!(result.iter().any(|result| matches!(
        result,
        ScheduledResult::Recovered {
            outcome: RecoveryOutcome::Completed(GlobalStatus::TimeoutRollbacked),
            ..
        }
    )));
    let mut socket = peer_task.await.unwrap();
    assert!(scheduler.run_once_at(1102).await.unwrap().is_empty());
    silent(&mut socket).await;
    assert!(scheduler
        .task(&xid(4001))
        .await
        .unwrap()
        .unwrap()
        .is_finished());
    connection.shutdown().await.unwrap();
    // 持久退避及独立新池/新调度器重开；到期前不发送任何帧。
    prepare(
        &store,
        4002,
        GlobalStatus::Committing,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    let peer_task = tokio::spawn(async move {
        for success in [false, true] {
            let frame = peer::read(&mut socket).await;
            answer(&mut socket, frame, 4002, true, success).await;
        }
        socket
    });
    scheduler.run_once_at(2000).await.unwrap();
    let task = scheduler.task(&xid(4002)).await.unwrap().unwrap();
    assert_eq!((task.attempts(), task.next_attempt_ms()), (1, 2100));
    assert!(scheduler.run_once_at(2099).await.unwrap().is_empty());
    let reopened_pool = MySqlPoolOptions::new()
        .max_connections(1)
        .acquire_timeout(Duration::from_millis(200))
        .connect_with(options)
        .await
        .unwrap();
    let reopened = MySqlTransactionStore::new(reopened_pool.clone());
    let resumed = make_scheduler(reopened.clone(), &connection, policy);
    assert_eq!(resumed.task(&xid(4002)).await.unwrap().unwrap(), task);
    resumed.run_once_at(2100).await.unwrap();
    let task = resumed.task(&xid(4002)).await.unwrap().unwrap();
    assert_eq!(task.attempts(), 2);
    assert!(task.is_finished());
    let _socket = peer_task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 预算耗尽只挂起，保留原 RollbackRetrying、分支和锁。
    prepare(
        &store,
        4003,
        GlobalStatus::Rollbacking,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    let peer_task = tokio::spawn(async move {
        for _ in 0..2 {
            let frame = peer::read(&mut socket).await;
            answer(&mut socket, frame, 4003, false, false).await;
        }
        socket
    });
    scheduler.run_once_at(3000).await.unwrap();
    scheduler.run_once_at(3100).await.unwrap();
    assert!(scheduler.run_once_at(3299).await.unwrap().is_empty());
    assert!(scheduler
        .run_once_at(3300)
        .await
        .unwrap()
        .iter()
        .any(|result| matches!(result, ScheduledResult::BudgetExhausted { .. })));
    let task = scheduler.task(&xid(4003)).await.unwrap().unwrap();
    assert!(task.is_suspended());
    assert_eq!(task.attempts(), 2);
    assert_eq!(
        store
            .load_global(&xid(4003))
            .await
            .unwrap()
            .unwrap()
            .0
            .status(),
        GlobalStatus::RollbackRetrying
    );
    let mut socket = peer_task.await.unwrap();
    assert!(scheduler.run_once_at(999999).await.unwrap().is_empty());
    silent(&mut socket).await;
    connection.shutdown().await.unwrap();
    // 全局停止不预留，分支停止只预留一次后挂起。
    prepare(
        &store,
        4004,
        GlobalStatus::StopRollbackOrRollbackRetry,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    prepare(
        &store,
        4005,
        GlobalStatus::RollbackRetrying,
        1000,
        100,
        BranchStatus::StopRetry,
    )
    .await;
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    scheduler.run_once_at(4000).await.unwrap();
    silent(&mut socket).await;
    assert_eq!(
        scheduler
            .task(&xid(4004))
            .await
            .unwrap()
            .unwrap()
            .attempts(),
        0
    );
    let task = scheduler.task(&xid(4005)).await.unwrap().unwrap();
    assert!(task.is_suspended());
    assert_eq!(task.attempts(), 1);
    connection.shutdown().await.unwrap();
    // 两帧同时在途证明并发预算能派发多个任务；早期失败不能饿死第二个全局。
    for id in [4006, 4007] {
        prepare(
            &store,
            id,
            GlobalStatus::Committing,
            1000,
            100,
            BranchStatus::Registered,
        )
        .await;
    }
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    let peer_task = tokio::spawn(async move {
        let first = peer::read(&mut socket).await;
        let second = peer::read(&mut socket).await;
        let ids = [&first, &second].map(|frame| match frame.body.as_ref().unwrap() {
            Message::BranchCommitRequest(request) => request.branch_id / 10,
            _ => panic!("wrong concurrent request"),
        });
        assert!(ids.contains(&4006) && ids.contains(&4007));
        answer(&mut socket, first, ids[0], true, ids[0] == 4007).await;
        answer(&mut socket, second, ids[1], true, ids[1] == 4007).await;
        let frame = peer::read(&mut socket).await;
        answer(&mut socket, frame, 4006, true, false).await;
        socket
    });
    scheduler.run_once_at(5000).await.unwrap();
    assert!(scheduler
        .task(&xid(4007))
        .await
        .unwrap()
        .unwrap()
        .is_finished());
    assert!(scheduler.run_once_at(5001).await.unwrap().is_empty());
    scheduler.run_once_at(5100).await.unwrap();
    scheduler.run_once_at(5300).await.unwrap();
    assert!(scheduler
        .task(&xid(4006))
        .await
        .unwrap()
        .unwrap()
        .is_suspended());
    let _socket = peer_task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 取消批次保留预留次数，竞争者不多消费预算，到期后重用原身份。
    prepare(
        &store,
        4008,
        GlobalStatus::Rollbacking,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    let (connection, mut socket) = wire().await;
    let first = Arc::new(make_scheduler(store.clone(), &connection, policy));
    let (seen_tx, seen_rx) = oneshot::channel();
    let peer_task = tokio::spawn(async move {
        let frame = peer::read(&mut socket).await;
        assert!(matches!(
            frame.body,
            Some(Message::BranchRollbackRequest(_))
        ));
        seen_tx.send(()).unwrap();
        let frame = peer::read(&mut socket).await;
        answer(&mut socket, frame, 4008, false, true).await;
        socket
    });
    let running = first.clone();
    let tick = tokio::spawn(async move { running.run_once_at(6000).await });
    seen_rx.await.unwrap();
    assert_eq!(first.task(&xid(4008)).await.unwrap().unwrap().attempts(), 1);
    let second = make_scheduler(reopened.clone(), &connection, policy);
    assert!(second
        .run_once_at(6100)
        .await
        .unwrap()
        .iter()
        .any(|event| matches!(event, ScheduledResult::Busy { .. })));
    assert_eq!(
        second.task(&xid(4008)).await.unwrap().unwrap().attempts(),
        1
    );
    tick.abort();
    assert!(tick.await.unwrap_err().is_cancelled());
    tokio::time::timeout(Duration::from_secs(3), async {
        loop {
            let results = second.run_once_at(6100).await.unwrap();
            if results.iter().any(|event| {
                matches!(
                    event,
                    ScheduledResult::Recovered {
                        outcome: RecoveryOutcome::Completed(GlobalStatus::Rollbacked),
                        ..
                    }
                )
            }) {
                break;
            }
            tokio::time::sleep(Duration::from_millis(20)).await;
        }
    })
    .await
    .unwrap();
    assert_eq!(
        second.task(&xid(4008)).await.unwrap().unwrap().attempts(),
        2
    );
    let _socket = peer_task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 提交与超时竞争同一原版本，只能持久一种决议。
    let original = prepare(
        &store,
        4009,
        GlobalStatus::Begin,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    let timeouts = TimeoutManager::new(store.clone(), policy);
    let (_, commit) = tokio::join!(
        timeouts.run_once_at(7000),
        store.apply(
            "client-commit-4009",
            StoreCommand::UpdateGlobal {
                session: original.with_status(GlobalStatus::Committing),
                expected_revision: 2
            }
        )
    );
    assert!(commit.is_ok() || commit == Err(StoreError::RevisionConflict));
    let (global, revision) = store.load_global(&xid(4009)).await.unwrap().unwrap();
    assert_eq!(revision, 3);
    let commit = global.status() == GlobalStatus::Committing;
    assert!(commit || global.status() == GlobalStatus::TimeoutRollbacking);
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    let peer_task = tokio::spawn(async move {
        let frame = peer::read(&mut socket).await;
        answer(&mut socket, frame, 4009, commit, true).await;
        socket
    });
    scheduler.run_once_at(7100).await.unwrap();
    let _socket = peer_task.await.unwrap();
    connection.shutdown().await.unwrap();
    // 真正生产循环使用数据库时钟，停止信号到来后完成当前批次并退出。
    let before: i64 =
        sqlx::query_scalar("SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS SIGNED)")
            .fetch_one(&pool)
            .await
            .unwrap();
    prepare(
        &store,
        4040,
        GlobalStatus::Begin,
        before - 1000,
        50,
        BranchStatus::Registered,
    )
    .await;
    let (connection, mut socket) = wire().await;
    let scheduler = Arc::new(make_scheduler(store.clone(), &connection, policy));
    let (_already_stopped, already_stopped_rx) = watch::channel(true);
    scheduler.run(already_stopped_rx).await.unwrap();
    let (closed, closed_rx) = watch::channel(false);
    drop(closed);
    scheduler.run(closed_rx).await.unwrap();
    assert_eq!(
        scheduler
            .task(&xid(4040))
            .await
            .unwrap()
            .unwrap()
            .attempts(),
        0
    );
    silent(&mut socket).await;
    let (stop_tx, stop_rx) = watch::channel(false);
    let running = scheduler.clone();
    let runner = tokio::spawn(async move { running.run(stop_rx).await });
    let frame = peer::read(&mut socket).await;
    answer(&mut socket, frame, 4040, false, true).await;
    stop_tx.send(true).unwrap();
    tokio::time::timeout(Duration::from_secs(3), runner)
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    let after: i64 =
        sqlx::query_scalar("SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS SIGNED)")
            .fetch_one(&pool)
            .await
            .unwrap();
    let task = scheduler.task(&xid(4040)).await.unwrap().unwrap();
    assert!(task.is_finished());
    assert!(task.next_attempt_ms() >= before + 100 && task.next_attempt_ms() <= after + 100);
    silent(&mut socket).await;
    connection.shutdown().await.unwrap();
    // 逐任务损坏错误必须由后台入口返回宿主，不能被丢弃后静默循环。
    prepare(
        &store,
        4050,
        GlobalStatus::Committing,
        1000,
        100,
        BranchStatus::Registered,
    )
    .await;
    sqlx::query(
        "UPDATE seata_rs_tc_branch_v1 SET payload=CONCAT(payload,X'20') WHERE branch_id=40501",
    )
    .execute(&pool)
    .await
    .unwrap();
    let (connection, mut socket) = wire().await;
    let scheduler = make_scheduler(store.clone(), &connection, policy);
    let (_keep_stop, stop_rx) = watch::channel(false);
    let failure = tokio::time::timeout(Duration::from_secs(3), scheduler.run(stop_rx))
        .await
        .unwrap();
    assert_eq!(failure, Err(StoreError::Corrupt));
    silent(&mut socket).await;
    let task = scheduler.task(&xid(4050)).await.unwrap().unwrap();
    assert_eq!(task.attempts(), 1);
    assert!(!task.is_finished());
    sqlx::query("UPDATE seata_rs_tc_branch_v1 SET payload=LEFT(payload,OCTET_LENGTH(payload)-1) WHERE branch_id=40501").execute(&pool).await.unwrap();
    let peer_task = tokio::spawn(async move {
        let frame = peer::read(&mut socket).await;
        answer(&mut socket, frame, 4050, true, true).await;
        socket
    });
    scheduler.run_once_at(task.next_attempt_ms()).await.unwrap();
    assert!(scheduler
        .task(&xid(4050))
        .await
        .unwrap()
        .unwrap()
        .is_finished());
    let _socket = peer_task.await.unwrap();
    connection.shutdown().await.unwrap();
    reopened_pool.close().await;
    pool.close().await;
    println!(
        "TC_SCHEDULER_DURABLE_BACKOFF_TIMEOUT_REOPEN_BUDGET_CONCURRENCY_CANCEL_DRAIN_VERIFIED"
    );
}
