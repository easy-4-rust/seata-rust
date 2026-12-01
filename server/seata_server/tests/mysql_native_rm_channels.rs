//! 正式 ResourceManager 连入 TC 原生会话；资源夹具不是 SQL/Undo 实现。
#![allow(clippy::unwrap_used)]
#[path = "../../../crates/seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;
use seata_protocol::protocol::RegisterRMResponse;
use seata_protocol::transaction::{BranchReportRequest, BranchReportResponse};
use seata_protocol::{BranchStatus, BranchType, GlobalStatus, Message};
use seata_rm::{
    BranchIdentity, BranchPhase, BranchRecordState, FileBranchStore, JournalOptions,
    ResourceCatalog, ResourceManager,
};
use seata_server::{
    BranchCallError, BranchInvoker, BranchSession, GlobalSession, LockManager,
    MySqlTransactionStore, RecoveryDirection, RecoveryEngine, RecoveryOutcome, RmChannelKey,
    RmChannelRegistry, StoreCommand, TransactionStore,
};
use seata_transport::{ResourceKey, TcpConnection};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{path::PathBuf, sync::atomic::Ordering, time::Duration};
use tokio::net::TcpListener;

fn xid(id: i64) -> String {
    format!("127.0.0.1:8091:{id}")
}
async fn prepare(
    store: &MySqlTransactionStore,
    id: i64,
    client: &str,
) -> (GlobalSession, BranchSession) {
    let session = GlobalSession::new(xid(id), id, GlobalStatus::Begin, 300000, 1000).unwrap();
    store
        .apply(
            &format!("create-{id}"),
            StoreCommand::CreateGlobal(session.clone()),
        )
        .await
        .unwrap();
    let branch = BranchSession::new(
        xid(id),
        id,
        id * 10 + 1,
        BranchType::At,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some("mysql://exact-resource".into()),
        Some(format!("orders:{}", id * 10 + 1)),
        Some(client.into()),
        Some("native-original-nonce".into()),
    )
    .unwrap();
    store
        .apply(
            &format!("register-{id}"),
            StoreCommand::SaveBranch {
                session: branch.clone(),
                expected_revision: 1,
            },
        )
        .await
        .unwrap();
    (session, branch)
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and an actual ResourceManager journal"]
async fn inbound_formal_rm_routes_durable_commit_rollback_idempotence_and_missing_route_retry() {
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
        .connect_with(options)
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
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let path = PathBuf::from(std::env::var("SEATA_TC_RM_JOURNAL").unwrap());
    let resource = rm_fixture::resource();
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    catalog.register(resource.clone()).unwrap();
    let journal_options = JournalOptions::new(16, 1048576, 65536, 16).unwrap();
    let journal = FileBranchStore::open(path.clone(), journal_options)
        .await
        .unwrap();
    let rm = ResourceManager::builder(
        rm_fixture::settings(listener.local_addr().unwrap()),
        rm_fixture::registration(),
        catalog,
        journal,
    )
    .request_timeout(Duration::from_secs(2))
    .callback_timeout(Duration::from_secs(2))
    .build()
    .unwrap();
    let (socket, remote) = listener.accept().await.unwrap();
    let mut server = TcpConnection::accept(socket, rm_fixture::peer::config(8)).unwrap();
    let request = server.next_request().await.unwrap();
    match request.message().body.as_ref().unwrap() {
        Message::RegisterRMRequest(registration) => {
            assert_eq!(registration.application_id.as_deref(), Some("rm-app"));
            assert_eq!(registration.transaction_service_group, "rm-group");
            assert_eq!(
                registration.extra_data.as_deref(),
                Some("rm-public-fixture")
            );
            assert_eq!(
                registration.resource_ids.as_deref(),
                Some("mysql://exact-resource")
            );
        }
        _ => panic!("RM must register first"),
    }
    // 本验收宿主已核对固定身份/角色/资源；生产认证和注册处理器仍须后续实现。
    let client_id = format!("rm-app:{}:{}", remote.ip(), remote.port());
    let key = RmChannelKey::new(
        client_id.clone(),
        "mysql://exact-resource".into(),
        BranchType::At,
    )
    .unwrap();
    let registry = RmChannelRegistry::new(8, Duration::from_secs(2)).unwrap();
    registry
        .replace(key.clone(), None, server.handle())
        .unwrap();
    request
        .respond(
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: Some("2.5.0".into()),
            }),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    let (session, branch) = prepare(&store, 5001, &client_id).await;
    // 正式 RM 的一阶段报告也从同一条已接受连接进入，由验收宿主持久化后回包。
    let client = rm.client();
    let report = tokio::spawn(async move {
        client
            .branch_report(BranchReportRequest {
                xid: Some(xid(5001)),
                branch_id: 50011,
                status: BranchStatus::PhaseOneDone,
                resource_id: Some("mysql://exact-resource".into()),
                application_data: Some("native-original-nonce".into()),
                branch_type: BranchType::At,
            })
            .await
    });
    let event = server.next_request().await.unwrap();
    match event.message().body.as_ref().unwrap() {
        Message::BranchReportRequest(value) => {
            assert_eq!(value.xid.as_deref(), Some(xid(5001).as_str()));
            assert_eq!(value.branch_id, 50011);
            assert_eq!(value.status, BranchStatus::PhaseOneDone);
            assert_eq!(value.branch_type, BranchType::At);
            assert_eq!(value.resource_id.as_deref(), Some("mysql://exact-resource"));
            assert_eq!(
                value.application_data.as_deref(),
                Some("native-original-nonce")
            );
        }
        _ => panic!("wrong report family"),
    }
    store
        .apply(
            "report-5001",
            StoreCommand::SaveBranch {
                session: branch.clone().with_status(BranchStatus::PhaseOneDone),
                expected_revision: 2,
            },
        )
        .await
        .unwrap();
    event
        .respond(
            Message::BranchReportResponse(BranchReportResponse {
                response: rm_fixture::peer::success(),
            }),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    report.await.unwrap().unwrap();
    store
        .apply(
            "decision-5001",
            StoreCommand::UpdateGlobal {
                session: session.with_status(GlobalStatus::Committing),
                expected_revision: 3,
            },
        )
        .await
        .unwrap();
    let engine =
        RecoveryEngine::new(store.clone(), registry.clone(), Duration::from_secs(2)).unwrap();
    assert_eq!(
        engine.recover(&xid(5001)).await.unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::Committed)
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 1);
    assert_eq!(
        registry
            .invoke(&branch, RecoveryDirection::Commit)
            .await
            .unwrap(),
        BranchStatus::PhaseTwoCommitted
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 1);
    let changed = branch
        .clone()
        .with_context(
            None,
            Some("mysql://exact-resource".into()),
            Some("orders:50011".into()),
            Some(client_id.clone()),
            Some("changed-original-context".into()),
        )
        .unwrap();
    assert_eq!(
        registry.invoke(&changed, RecoveryDirection::Commit).await,
        Err(BranchCallError::Rejected)
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 1);
    let (session, _) = prepare(&store, 5002, &client_id).await;
    store
        .apply(
            "decision-5002",
            StoreCommand::UpdateGlobal {
                session: session.with_status(GlobalStatus::Rollbacking),
                expected_revision: 2,
            },
        )
        .await
        .unwrap();
    assert_eq!(
        engine.recover(&xid(5002)).await.unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::Rollbacked)
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 2);
    let (session, _) = prepare(&store, 5003, &client_id).await;
    store
        .apply(
            "decision-5003",
            StoreCommand::UpdateGlobal {
                session: session.with_status(GlobalStatus::Committing),
                expected_revision: 2,
            },
        )
        .await
        .unwrap();
    assert!(registry.remove(&key, server.handle().generation()).unwrap());
    let before = server.handle().snapshot().write_attempted;
    assert_eq!(
        engine.recover(&xid(5003)).await.unwrap(),
        RecoveryOutcome::Retrying(GlobalStatus::CommitRetrying)
    );
    assert_eq!(server.handle().snapshot().write_attempted, before);
    assert_eq!(resource.actions.load(Ordering::SeqCst), 2);
    assert!(!store
        .is_lockable(
            &xid(5999),
            Some("mysql://exact-resource"),
            Some("orders:50031")
        )
        .await
        .unwrap());
    registry
        .replace(key.clone(), None, server.handle())
        .unwrap();
    assert_eq!(
        engine.recover(&xid(5003)).await.unwrap(),
        RecoveryOutcome::Completed(GlobalStatus::Committed)
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 3);
    for id in [5001, 5002, 5003] {
        assert!(store.load_branches(&xid(id)).await.unwrap().is_empty());
        assert!(store
            .is_lockable(
                &xid(5999),
                Some("mysql://exact-resource"),
                Some(&format!("orders:{}", id * 10 + 1))
            )
            .await
            .unwrap());
    }
    assert!(registry.remove(&key, server.handle().generation()).unwrap());
    rm.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
    let reopened = FileBranchStore::open(path, journal_options).await.unwrap();
    for (id, phase) in [
        (5001, BranchPhase::Commit),
        (5002, BranchPhase::Rollback),
        (5003, BranchPhase::Commit),
    ] {
        let identity = BranchIdentity::new(
            xid(id),
            id * 10 + 1,
            ResourceKey::new(BranchType::At, "mysql://exact-resource".into()).unwrap(),
            Some("native-original-nonce".into()),
        )
        .unwrap();
        let lease = reopened.lease(identity, phase).await.unwrap();
        assert_eq!(lease.state(), Some(BranchRecordState::Completed));
    }
    drop(reopened);
    pool.close().await;
    println!(
        "TC_INBOUND_FORMAL_RM_REPORT_COMMIT_ROLLBACK_JOURNAL_IDEMPOTENCE_ROUTE_RETRY_VERIFIED"
    );
}
