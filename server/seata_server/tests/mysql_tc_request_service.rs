//! 有界原生 TC 请求服务及正式 TM/RM 联试。
#![allow(clippy::unwrap_used)]
use seata_protocol::protocol::{RegisterRMRequest, RegisterTMRequest};
use seata_protocol::transaction::{
    BranchRegisterRequest, BranchReportRequest, GlobalBeginRequest, GlobalCommitRequest,
    GlobalLockQueryRequest, GlobalStatusRequest,
};
use seata_protocol::{BranchStatus, BranchType, GlobalStatus, Message, RequestType, ResultCode};
use seata_rm::{
    BranchIdentity, BranchPhase, BranchRecordState, FileBranchStore, JournalOptions,
    ResourceCatalog, ResourceManager,
};
use seata_server::{
    MySqlTransactionStore, StoreError, TcIdGenerator, TcServer, TcServerConfig, TransactionStore,
};
use seata_server::{TcAccessPolicy, TcCredential, TcRole};
use seata_tm::{TransactionCompletion, TransactionConfig, TransactionManager};
use seata_transport::{RegistrationIdentity, ResourceKey, TcpConnection};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{
    net::SocketAddr,
    path::PathBuf,
    sync::{atomic::Ordering, Arc},
    time::Duration,
};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::watch,
};
#[path = "../../../crates/seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;

const TM_SECRET: &str = "owned-tc-tm-registration-secret";
const RM_SECRET: &str = "owned-tc-rm-registration-secret";
fn credential(
    app: &str,
    group: &str,
    instance: &str,
    role: TcRole,
    secret: &str,
    resource: Option<&str>,
) -> TcCredential {
    TcCredential::new(
        app.into(),
        group.into(),
        instance.into(),
        role,
        secret.into(),
        resource
            .map(|id| vec![ResourceKey::new(BranchType::At, id.into()).unwrap()])
            .unwrap_or_default(),
    )
    .unwrap()
}
fn registration(
    role: TcRole,
    app: &str,
    group: &str,
    secret: &str,
    resource: Option<&str>,
) -> Message {
    if role == TcRole::Tm {
        Message::RegisterTMRequest(RegisterTMRequest {
            version: "1.1.0".into(),
            application_id: app.into(),
            transaction_service_group: group.into(),
            extra_data: secret.into(),
        })
    } else {
        Message::RegisterRMRequest(RegisterRMRequest {
            version: "1.1.0".into(),
            application_id: Some(app.into()),
            transaction_service_group: group.into(),
            extra_data: Some(secret.into()),
            resource_ids: resource.map(str::to_owned),
        })
    }
}
async fn raw(address: SocketAddr, registration: Message, accepted: bool) -> TcpConnection {
    let connection = TcpConnection::connect(address, rm_fixture::peer::config(8))
        .await
        .unwrap();
    let reply = connection
        .handle()
        .request(registration, Duration::from_secs(2))
        .await
        .unwrap();
    match reply.body.unwrap() {
        Message::RegisterTMResponse(reply) => assert_eq!(reply.identified, accepted),
        Message::RegisterRMResponse(reply) => assert_eq!(reply.identified, accepted),
        _ => panic!("wrong registration response"),
    };
    connection
}
fn branch(xid: &str) -> BranchRegisterRequest {
    BranchRegisterRequest {
        xid: Some(xid.into()),
        branch_type: BranchType::At,
        resource_id: Some("mysql://exact-resource".into()),
        lock_key: Some("orders:1".into()),
        application_data: Some("original-service-context".into()),
    }
}

#[test]
fn explicit_tc_registration_has_no_implicit_anonymous_identity() {
    assert!(TcAccessPolicy::new(Vec::new()).is_err());
    assert!(TcCredential::new(
        "tm".into(),
        "group".into(),
        "tm-instance".into(),
        TcRole::Tm,
        "short".into(),
        Vec::new()
    )
    .is_err());
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL, a fresh ID domain, formal TM/RM and native sockets"]
async fn authenticated_tc_service_issues_ids_and_coordinates_original_tm_rm_requests() {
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
        include_str!("../migrations/004_tc_ids.sql"),
    ] {
        sqlx::raw_sql(ddl).execute(&pool).await.unwrap();
    }
    let store = MySqlTransactionStore::new(pool.clone());
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let policy = TcAccessPolicy::new(vec![
        credential(
            "tm-app",
            "tc-group",
            "tm-instance",
            TcRole::Tm,
            TM_SECRET,
            None,
        ),
        credential(
            "rm-app",
            "tc-group",
            "rm-instance",
            TcRole::Rm,
            RM_SECRET,
            Some("mysql://exact-resource"),
        ),
        credential(
            "other-app",
            "tc-group",
            "other-instance",
            TcRole::Tm,
            "owned-other-tm-registration-secret",
            None,
        ),
        credential(
            "probe-resource",
            "tc-group",
            "probe-resource-instance",
            TcRole::Rm,
            "owned-resource-probe-secret",
            Some("mysql://other-resource"),
        ),
        credential(
            "probe-group",
            "other-group",
            "probe-group-instance",
            TcRole::Rm,
            "owned-group-probe-secret",
            Some("mysql://exact-resource"),
        ),
    ])
    .unwrap();
    let debug = format!("{policy:?}");
    assert!(!debug.contains(TM_SECRET) && !debug.contains(RM_SECRET));
    let config = TcServerConfig::new(
        address,
        rm_fixture::peer::config(16),
        16,
        128,
        Duration::from_secs(3),
    )
    .unwrap();
    let server = Arc::new(TcServer::new(config, store.clone(), policy).unwrap());
    let (stop_tx, stop_rx) = watch::channel(false);
    let serving = server.clone();
    let service = tokio::spawn(async move { serving.serve(listener, stop_rx).await });
    let bad = raw(
        address,
        registration(
            TcRole::Tm,
            "tm-app",
            "tc-group",
            "incorrect-registration-secret",
            None,
        ),
        false,
    )
    .await;
    bad.shutdown().await.unwrap();
    let unauth = TcpConnection::connect(address, rm_fixture::peer::config(8))
        .await
        .unwrap();
    assert!(unauth
        .handle()
        .request(
            Message::GlobalBeginRequest(GlobalBeginRequest {
                timeout: 60000,
                transaction_name: Some("unauthenticated".into())
            }),
            Duration::from_secs(2)
        )
        .await
        .is_err());
    unauth.shutdown().await.unwrap();
    let tm = TransactionManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new(
            "1.1.0".into(),
            "tm-app".into(),
            "tc-group".into(),
            Some(TM_SECRET.into()),
        )
        .unwrap(),
    )
    .request_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let journal_path = PathBuf::from(std::env::var("SEATA_TC_RM_JOURNAL").unwrap());
    let journal_options = JournalOptions::new(16, 1048576, 65536, 16).unwrap();
    let resource = rm_fixture::resource();
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    catalog.register(resource.clone()).unwrap();
    let rm = ResourceManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new(
            "1.1.0".into(),
            "rm-app".into(),
            "tc-group".into(),
            Some(RM_SECRET.into()),
        )
        .unwrap(),
        catalog,
        FileBranchStore::open(journal_path.clone(), journal_options)
            .await
            .unwrap(),
    )
    .request_timeout(Duration::from_secs(3))
    .callback_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let config = TransactionConfig::builder("原生请求服务".into())
        .transaction_timeout(Duration::from_secs(60))
        .build()
        .unwrap();
    let mut first = tm.begin(&config).await.unwrap();
    let x1 = first.xid().as_str().to_owned();
    assert!(x1.starts_with(&address.to_string()));
    let one = rm
        .client()
        .branch_register_with_receipt(branch(&x1))
        .await
        .unwrap();
    let b1 = one.identity().branch_id();
    assert!(b1 > 0);
    rm.client()
        .branch_report(BranchReportRequest {
            xid: Some(x1.clone()),
            branch_id: b1,
            status: BranchStatus::PhaseOneDone,
            resource_id: None,
            application_data: None,
            branch_type: BranchType::At,
        })
        .await
        .unwrap();
    let original = store.load_branches(&x1).await.unwrap();
    assert_eq!(original.len(), 1);
    assert_eq!(original[0].application_data(), None);
    assert_eq!(original[0].client_id(), Some("rm-instance"));
    let mut second = tm.begin(&config).await.unwrap();
    let x2 = second.xid().as_str().to_owned();
    assert_ne!(x1, x2);
    assert!(
        !rm.client()
            .lock_query(GlobalLockQueryRequest {
                xid: Some(x2.clone()),
                branch_type: BranchType::At,
                resource_id: Some("mysql://exact-resource".into()),
                lock_key: Some("orders:1".into()),
                application_data: None
            })
            .await
            .unwrap()
            .lockable
    );
    assert!(rm
        .client()
        .branch_register_with_receipt(branch(&x2))
        .await
        .is_err());
    assert!(store.load_branches(&x2).await.unwrap().is_empty());
    let before = store.load_global(&x1).await.unwrap();
    let role_probe = raw(
        address,
        registration(TcRole::Tm, "tm-app", "tc-group", TM_SECRET, None),
        true,
    )
    .await;
    let reply = role_probe
        .handle()
        .request(
            Message::BranchRegisterRequest(branch(&x1)),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    assert!(
        matches!(reply.body,Some(Message::BranchRegisterResponse(value)) if value.response.result_code==ResultCode::Failed)
    );
    role_probe.shutdown().await.unwrap();
    let other = raw(
        address,
        registration(
            TcRole::Tm,
            "other-app",
            "tc-group",
            "owned-other-tm-registration-secret",
            None,
        ),
        true,
    )
    .await;
    for message in [
        Message::GlobalStatusRequest(GlobalStatusRequest {
            xid: Some(x1.clone()),
            extra_data: None,
        }),
        Message::GlobalCommitRequest(GlobalCommitRequest {
            xid: Some(x1.clone()),
            extra_data: None,
        }),
    ] {
        let reply = other
            .handle()
            .request(message, Duration::from_secs(2))
            .await
            .unwrap();
        match reply.body.unwrap() {
            Message::GlobalStatusResponse(value) => {
                assert_eq!(value.response.result_code, ResultCode::Failed)
            }
            Message::GlobalCommitResponse(value) => {
                assert_eq!(value.response.result_code, ResultCode::Failed)
            }
            _ => panic!("wrong denied family"),
        }
    }
    other.shutdown().await.unwrap();
    for (app, group, secret, resource_id) in [
        (
            "probe-resource",
            "tc-group",
            "owned-resource-probe-secret",
            "mysql://other-resource",
        ),
        (
            "probe-group",
            "other-group",
            "owned-group-probe-secret",
            "mysql://exact-resource",
        ),
    ] {
        let probe = raw(
            address,
            registration(TcRole::Rm, app, group, secret, Some(resource_id)),
            true,
        )
        .await;
        let reply = probe
            .handle()
            .request(
                Message::BranchRegisterRequest(branch(&x1)),
                Duration::from_secs(2),
            )
            .await
            .unwrap();
        assert!(
            matches!(reply.body,Some(Message::BranchRegisterResponse(value)) if value.response.result_code==ResultCode::Failed)
        );
        probe.shutdown().await.unwrap();
    }
    assert_eq!(store.load_global(&x1).await.unwrap(), before);
    assert_eq!(store.load_branches(&x1).await.unwrap(), original);
    // 对端重复 wire ID 被关闭，不能绕过持久操作身份创建另一个全局。
    let count_before: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_global_v1")
        .fetch_one(&pool)
        .await
        .unwrap();
    let mut duplicate = TcpStream::connect(address).await.unwrap();
    let mut frame = rm_fixture::peer::reply(
        77,
        registration(TcRole::Tm, "tm-app", "tc-group", TM_SECRET, None),
    );
    frame.message_type = RequestType::RequestSync;
    rm_fixture::peer::write(&mut duplicate, frame.clone()).await;
    rm_fixture::peer::read(&mut duplicate).await;
    frame.body = Some(Message::GlobalBeginRequest(GlobalBeginRequest {
        timeout: 60000,
        transaction_name: Some("duplicate-wire".into()),
    }));
    rm_fixture::peer::write(&mut duplicate, frame).await;
    rm_fixture::peer::eof(&mut duplicate).await;
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT COUNT(*) FROM seata_rs_tc_global_v1")
            .fetch_one(&pool)
            .await
            .unwrap(),
        count_before
    );
    assert!(
        matches!(first.commit().await.unwrap(),TransactionCompletion::Observed{outcome,..} if outcome.status()==GlobalStatus::Committed)
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 1);
    let two = rm
        .client()
        .branch_register_with_receipt(branch(&x2))
        .await
        .unwrap();
    let b2 = two.identity().branch_id();
    assert!(b2 > b1);
    assert!(
        matches!(second.rollback().await.unwrap(),TransactionCompletion::Observed{outcome,..} if outcome.status()==GlobalStatus::Rollbacked)
    );
    assert_eq!(resource.actions.load(Ordering::SeqCst), 2);
    // 真实数据库时钟到期后 Commit 不得反转成成功提交。
    let expired = raw(
        address,
        registration(TcRole::Tm, "tm-app", "tc-group", TM_SECRET, None),
        true,
    )
    .await;
    let reply = expired
        .handle()
        .request(
            Message::GlobalBeginRequest(GlobalBeginRequest {
                timeout: 1,
                transaction_name: Some("expire-before-commit".into()),
            }),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    let x3 = match reply.body.unwrap() {
        Message::GlobalBeginResponse(value) => value.xid.unwrap(),
        _ => panic!("wrong Begin"),
    };
    tokio::time::timeout(Duration::from_secs(2), async {
        loop {
            let now: i64 = sqlx::query_scalar(
                "SELECT CAST(UNIX_TIMESTAMP(CURRENT_TIMESTAMP(3))*1000 AS SIGNED)",
            )
            .fetch_one(&pool)
            .await
            .unwrap();
            let global = store.load_global(&x3).await.unwrap().unwrap().0;
            if now > global.begin_time() + i64::from(global.timeout()) {
                break;
            }
            tokio::task::yield_now().await;
        }
    })
    .await
    .unwrap();
    let reply = expired
        .handle()
        .request(
            Message::GlobalCommitRequest(GlobalCommitRequest {
                xid: Some(x3.clone()),
                extra_data: None,
            }),
            Duration::from_secs(3),
        )
        .await
        .unwrap();
    assert!(
        matches!(reply.body,Some(Message::GlobalCommitResponse(value)) if value.response.result_code==ResultCode::Success&&value.global_status==GlobalStatus::TimeoutRollbacked)
    );
    expired.shutdown().await.unwrap();
    assert_eq!(
        tm.get_status(first.xid()).await.unwrap().status(),
        GlobalStatus::Committed
    );
    drop(first);
    drop(second);
    tm.shutdown().await.unwrap();
    rm.shutdown().await.unwrap();
    stop_tx.send(true).unwrap();
    tokio::time::timeout(Duration::from_secs(3), service)
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(server.registered_channels().unwrap(), 0);
    // 发号回执持久重放不消费新号，改写拒绝；重开和重执行迁移不重置序列。
    let ids = TcIdGenerator::new(pool.clone());
    let reserved = ids
        .for_operation("allocator-replay", [11; 32])
        .await
        .unwrap();
    assert_eq!(
        ids.for_operation("allocator-replay", [11; 32])
            .await
            .unwrap(),
        reserved
    );
    assert_eq!(
        ids.for_operation("allocator-replay", [12; 32]).await,
        Err(StoreError::OperationConflict)
    );
    let next: i64 = sqlx::query_scalar("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
        .fetch_one(&pool)
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/004_tc_ids.sql"))
        .execute(&pool)
        .await
        .unwrap();
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
            .fetch_one(&pool)
            .await
            .unwrap(),
        next
    );
    let reopened_pool = MySqlPoolOptions::new()
        .max_connections(1)
        .connect_with(options)
        .await
        .unwrap();
    let reopened = TcIdGenerator::new(reopened_pool.clone());
    assert_eq!(
        reopened
            .for_operation("allocator-replay", [11; 32])
            .await
            .unwrap(),
        reserved
    );
    assert_eq!(reopened.next_id().await.unwrap(), next);
    assert!(next > reserved);
    let journal = FileBranchStore::open(journal_path, journal_options)
        .await
        .unwrap();
    for (xid, id, phase, data) in [
        (&x1, b1, BranchPhase::Commit, None),
        (
            &x2,
            b2,
            BranchPhase::Rollback,
            Some("original-service-context"),
        ),
    ] {
        let identity = BranchIdentity::new(
            xid.clone(),
            id,
            ResourceKey::new(BranchType::At, "mysql://exact-resource".into()).unwrap(),
            data.map(str::to_owned),
        )
        .unwrap();
        let lease = journal.lease(identity, phase).await.unwrap();
        assert_eq!(lease.state(), Some(BranchRecordState::Completed));
    }
    drop(journal);
    let globals = vec![x1, x2, x3];
    println!(
        "TC_REQUEST_SERVICE_MANIFEST {}",
        serde_json::json!({"globals":globals,"branches":[b1,b2],"resource_actions":2,"reserved_id":reserved,"next_after_reopen":next})
    );
    reopened_pool.close().await;
    pool.close().await;
    println!("TC_REQUEST_AUTH_FORMAL_TM_RM_BEGIN_REGISTER_REPORT_LOCK_END_ID_REOPEN_VERIFIED");
}
