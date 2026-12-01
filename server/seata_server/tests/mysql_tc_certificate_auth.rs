//! 真实 mTLS/数据库下的显式叶证书授权，不把受信 CA 当作应用授权。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
use seata_protocol::{
    protocol::{RegisterRMRequest, RegisterTMRequest},
    transaction::BranchRegisterRequest,
    BranchType, GlobalStatus, Message,
};
use seata_rm::{
    BranchPhase, BranchRecordState, FileBranchStore, JournalOptions, ResourceCatalog,
    ResourceManager,
};
use seata_server::{
    MySqlTransactionStore, TcAccessPolicy, TcCredential, TcRole, TcServer, TcServerConfig,
};
use seata_tm::{TransactionCompletion, TransactionConfig, TransactionManager};
use seata_transport::{RegistrationIdentity, TcpConnection, TlsClientConfig};
use sha2::{Digest, Sha256};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{
    path::PathBuf,
    process::Command,
    sync::{atomic::Ordering, Arc},
    time::Duration,
};
use tokio::{net::TcpListener, sync::watch};
#[path = "support/host_fixture.rs"]
mod fixture;
#[path = "support/tc_child.rs"]
mod process;
#[path = "../../../crates/seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;
fn registration(
    role: TcRole,
    app: &str,
    group: &str,
    extra: &str,
    resource: Option<&str>,
) -> Message {
    if role == TcRole::Tm {
        Message::RegisterTMRequest(RegisterTMRequest {
            version: "2.5.0".into(),
            application_id: app.into(),
            transaction_service_group: group.into(),
            extra_data: extra.into(),
        })
    } else {
        Message::RegisterRMRequest(RegisterRMRequest {
            version: "2.5.0".into(),
            application_id: Some(app.into()),
            transaction_service_group: group.into(),
            extra_data: Some(extra.into()),
            resource_ids: resource.map(str::to_owned),
        })
    }
}
async fn identified(connection: TcpConnection, message: Message, expected: bool) {
    let reply = connection
        .handle()
        .request(message, Duration::from_secs(3))
        .await
        .unwrap();
    let accepted = match reply.body.unwrap() {
        Message::RegisterTMResponse(r) => r.identified,
        Message::RegisterRMResponse(r) => r.identified,
        _ => panic!("wrong response family"),
    };
    assert_eq!(accepted, expected);
    connection.shutdown().await.unwrap();
}
async fn probe(
    address: std::net::SocketAddr,
    tls: &TlsClientConfig,
    message: Message,
    expected: bool,
) {
    identified(
        TcpConnection::connect_tls(address, rm_fixture::peer::config(8), tls)
            .await
            .unwrap(),
        message,
        expected,
    )
    .await;
}
#[tokio::test]
#[ignore = "requires owned empty MySQL, two valid client CAs and independent certificate-bound TC process"]
async fn certificate_bound_registration_rejects_other_trusted_leaf_and_keeps_original_identity_flow(
) {
    let port = std::env::var("SEATA_TC_STORE_MYSQL_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    drop(listener);
    let mut fixture = fixture::Fixture::new(port, address);
    let other = fixture::tls_peer::Pki::new();
    std::fs::write(fixture.directory.join("other-ca.der"), &other.root).unwrap();
    fixture.value["tls"]["client_ca_der_files"] = serde_json::json!(["ca.der", "other-ca.der"]);
    let pin: [u8; 32] = Sha256::digest(&fixture.pki.client_certificate).into();
    for credential in fixture.value["credentials"].as_array_mut().unwrap() {
        credential.as_object_mut().unwrap().remove("secret_file");
        credential["auth_mode"] = serde_json::json!("peer_certificate");
        credential["peer_certificate_sha256"] = serde_json::json!(format!(
            "{:x}",
            Sha256::digest(&fixture.pki.client_certificate)
        ));
    }
    fixture.value["credentials"].as_array_mut().unwrap().push(serde_json::json!({"application_id":"shared-tm","group":"host-group","client_id":"shared-instance","role":"tm","secret_file":"tm.secret","resources":[]}));
    let config = fixture.config();
    let executable = fixture.executable();
    let mut migrate = Command::new(&executable);
    migrate.arg("migrate-fresh").arg(&config);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        migrate.creation_flags(0x08000000);
    }
    assert!(migrate.output().unwrap().status.success());
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(port)
        .username("root")
        .password("tc-store-owned-fixture-only")
        .database("tc_store")
        .ssl_mode(MySqlSslMode::Disabled);
    let pool = MySqlPoolOptions::new()
        .max_connections(8)
        .connect_with(options)
        .await
        .unwrap();
    let mut child = process::TcChild::start(&executable, &config);
    child.ready();
    let tls = fixture.pki.client("seata.example.test");
    let foreign = other.client_with_roots("seata.example.test", fixture.pki.root.clone());
    // 两个 CA 均在服务端信任集内；另一个有效叶证书仍被原生注册处理器拒绝。
    probe(
        address,
        &foreign,
        registration(
            TcRole::Tm,
            "host-tm",
            "host-group",
            "owned-tc-host-tm-secret",
            None,
        ),
        false,
    )
    .await;
    for (role, app, group, resource) in [
        (TcRole::Tm, "unapproved-app", "host-group", None),
        (TcRole::Tm, "host-tm", "wrong-group", None),
        (
            TcRole::Rm,
            "host-tm",
            "host-group",
            Some("mysql://exact-resource"),
        ),
        (
            TcRole::Rm,
            "host-rm",
            "host-group",
            Some("mysql://unapproved-resource"),
        ),
    ] {
        probe(
            address,
            &tls,
            registration(role, app, group, "sdk-metadata-without-a-secret", resource),
            false,
        )
        .await;
    }
    // 证书模式没有替代共享秘密模式；正确证书仍须提供该模式的原秘密。
    probe(
        address,
        &tls,
        registration(TcRole::Tm, "shared-tm", "host-group", "", None),
        false,
    )
    .await;
    probe(
        address,
        &tls,
        registration(
            TcRole::Tm,
            "shared-tm",
            "host-group",
            "owned-tc-host-tm-secret",
            None,
        ),
        true,
    )
    .await;
    // 同一证书授权对象放入回环明文服务也不能认证，因为没有来自握手的指纹。
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let plain_address = listener.local_addr().unwrap();
    let policy = TcAccessPolicy::new(vec![TcCredential::for_certificate(
        "host-tm".into(),
        "host-group".into(),
        "plain-probe".into(),
        TcRole::Tm,
        pin,
        Vec::new(),
    )
    .unwrap()])
    .unwrap();
    let server = Arc::new(
        TcServer::new(
            TcServerConfig::new(
                plain_address,
                rm_fixture::peer::config(8),
                4,
                16,
                Duration::from_secs(2),
            )
            .unwrap(),
            MySqlTransactionStore::new(pool.clone()),
            policy,
        )
        .unwrap(),
    );
    let (stop, receiver) = watch::channel(false);
    let serving = server.clone();
    let task = tokio::spawn(async move { serving.serve(listener, receiver).await });
    identified(
        TcpConnection::connect(plain_address, rm_fixture::peer::config(8))
            .await
            .unwrap(),
        registration(TcRole::Tm, "host-tm", "host-group", "", None),
        false,
    )
    .await;
    stop.send(true).unwrap();
    task.await.unwrap().unwrap();
    for table in [
        "seata_rs_tc_global_v1",
        "seata_rs_tc_branch_v1",
        "seata_rs_tc_row_lock_v1",
        "seata_rs_tc_lock_claim_v1",
    ] {
        let count: i64 = sqlx::query_scalar(&format!("SELECT COUNT(*) FROM {table}"))
            .fetch_one(&pool)
            .await
            .unwrap();
        assert_eq!(count, 0);
    }
    let tm = TransactionManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new("2.5.0".into(), "host-tm".into(), "host-group".into(), None)
            .unwrap(),
    )
    .transport_tls(tls.clone())
    .request_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    let resource = rm_fixture::resource();
    catalog.register(resource.clone()).unwrap();
    let path = PathBuf::from(std::env::var("SEATA_TC_RM_JOURNAL").unwrap());
    let journal_options = JournalOptions::new(16, 1048576, 65536, 16).unwrap();
    let rm = ResourceManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new("2.5.0".into(), "host-rm".into(), "host-group".into(), None)
            .unwrap(),
        catalog,
        FileBranchStore::open(path.clone(), journal_options)
            .await
            .unwrap(),
    )
    .transport_tls(tls)
    .request_timeout(Duration::from_secs(3))
    .callback_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let transaction = TransactionConfig::builder("certificate-bound flow".into())
        .transaction_timeout(Duration::from_secs(60))
        .build()
        .unwrap();
    let mut identities = Vec::new();
    let mut globals = Vec::new();
    for phase in [BranchPhase::Commit, BranchPhase::Rollback] {
        let mut global = tm.begin(&transaction).await.unwrap();
        let xid = global.xid().as_str().to_owned();
        let registered = rm
            .client()
            .branch_register_with_receipt(BranchRegisterRequest {
                xid: Some(xid.clone()),
                branch_type: BranchType::At,
                resource_id: Some("mysql://exact-resource".into()),
                lock_key: Some("orders:certificate-auth".into()),
                application_data: Some("original-certificate-context".into()),
            })
            .await
            .unwrap();
        let expected = if phase == BranchPhase::Commit {
            GlobalStatus::Committed
        } else {
            GlobalStatus::Rollbacked
        };
        let completed = if phase == BranchPhase::Commit {
            global.commit().await.unwrap()
        } else {
            global.rollback().await.unwrap()
        };
        assert!(
            matches!(completed,TransactionCompletion::Observed{outcome,..} if outcome.status()==expected)
        );
        globals.push(xid);
        identities.push((registered.identity().clone(), phase));
    }
    assert_eq!(resource.actions.load(Ordering::SeqCst), 2);
    tm.shutdown().await.unwrap();
    rm.shutdown().await.unwrap();
    child.stop();
    assert!(std::net::TcpListener::bind(address).is_ok());
    let journal = FileBranchStore::open(path, journal_options).await.unwrap();
    for (identity, phase) in identities {
        assert_eq!(
            journal.lease(identity, phase).await.unwrap().state(),
            Some(BranchRecordState::Completed)
        );
    }
    drop(journal);
    println!(
        "TC_CERT_AUTH_MANIFEST {}",
        serde_json::json!({"globals":globals,"resource_actions":2,"other_valid_leaf_rejected":true,"plain_rejected":true,"shared_secret_preserved":true,"binary_sha256":format!("{:x}",Sha256::digest(std::fs::read(&executable).unwrap()))})
    );
    pool.close().await;
    println!("TC_CERTIFICATE_SCOPE_OTHER_TRUSTED_LEAF_PLAIN_REJECTED_FORMAL_TM_RM_VERIFIED");
}
