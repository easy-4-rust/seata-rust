//! 真实数据库下的服务端 mTLS 拒绝边界与正式 TM/RM 双向回调。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
use seata_protocol::protocol::RegisterTMRequest;
use seata_protocol::transaction::BranchRegisterRequest;
use seata_protocol::{BranchType, GlobalStatus, Message};
use seata_rm::{
    BranchIdentity, BranchPhase, BranchRecordState, FileBranchStore, JournalOptions,
    ResourceCatalog, ResourceManager,
};
use seata_server::{
    MySqlTransactionStore, TcAccessPolicy, TcCredential, TcRole, TcServer, TcServerConfig,
    TcServiceError, TcTlsConfig, TransactionStore,
};
use seata_tm::{TransactionCompletion, TransactionConfig, TransactionManager};
use seata_transport::{RegistrationIdentity, ResourceKey, TcpConnection};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{
    path::PathBuf,
    sync::{atomic::Ordering, Arc},
    time::Duration,
};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
    sync::watch,
};
use tokio_rustls::{
    rustls::{
        self,
        pki_types::{CertificateDer, PrivateKeyDer, ServerName},
        ClientConfig, RootCertStore,
    },
    TlsConnector,
};
#[path = "../../../crates/seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;
#[path = "../../../crates/seata_transport/tests/support/tls_peer.rs"]
mod tls_peer;
const TM_SECRET: &str = "owned-tc-tls-tm-secret";
const RM_SECRET: &str = "owned-tc-tls-rm-secret";
fn registration(secret: &str) -> Message {
    Message::RegisterTMRequest(RegisterTMRequest {
        version: "1.1.0".into(),
        application_id: "tls-tm".into(),
        transaction_service_group: "tls-group".into(),
        extra_data: secret.into(),
    })
}
async fn assert_no_native_registration(
    mut stream: impl tokio::io::AsyncWrite + tokio::io::AsyncRead + Unpin,
) {
    // TLS 1.3 客户端 connect 可能先于服务端校验完成；必须等待服务器关闭或发出 alert。
    let bytes = seata_protocol::v1::ProtocolEncoderV1::new(tls_peer::limits())
        .encode(&seata_protocol::protocol::RpcMessage {
            id: 77,
            message_type: seata_protocol::RequestType::RequestSync,
            codec: seata_protocol::SerializerType::Seata,
            compressor: seata_protocol::CompressorType::None,
            head_map: Default::default(),
            body: Some(registration(TM_SECRET)),
        })
        .unwrap();
    let _ = stream.write_all(&bytes).await;
    let mut response = [0; 128];
    let result = tokio::time::timeout(Duration::from_secs(3), stream.read(&mut response))
        .await
        .unwrap();
    if let Ok(size) = result {
        assert!(size == 0 || !response[..size].starts_with(&[0xda, 0xda]));
    }
}
#[tokio::test]
#[ignore = "requires exclusively owned MySQL, generated PKI, formal TLS TM/RM and native sockets"]
async fn tc_mtls_rejects_untrusted_peers_before_ids_and_preserves_formal_tm_rm_flow() {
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
        include_str!("../migrations/004_tc_ids.sql"),
    ] {
        sqlx::raw_sql(ddl).execute(&pool).await.unwrap();
    }
    let store = MySqlTransactionStore::new(pool.clone());
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let policy = TcAccessPolicy::new(vec![
        TcCredential::new(
            "tls-tm".into(),
            "tls-group".into(),
            "tls-tm-instance".into(),
            TcRole::Tm,
            TM_SECRET.into(),
            vec![],
        )
        .unwrap(),
        TcCredential::new(
            "tls-rm".into(),
            "tls-group".into(),
            "tls-rm-instance".into(),
            TcRole::Rm,
            RM_SECRET.into(),
            vec![ResourceKey::new(BranchType::At, "mysql://exact-resource".into()).unwrap()],
        )
        .unwrap(),
    ])
    .unwrap();
    let config = TcServerConfig::new_tls(
        address,
        tls_peer::config(Duration::from_secs(3)),
        8,
        128,
        Duration::from_secs(1),
    )
    .unwrap();
    let server = Arc::new(TcServer::new(config, store.clone(), policy).unwrap());
    let (stop_tx, stop_rx) = watch::channel(false);
    // TLS 专用实例不能通过明文入口启动，且不得接触编号。
    assert_eq!(
        server.clone().serve(listener, stop_rx.clone()).await,
        Err(TcServiceError::Invalid)
    );
    let listener = TcpListener::bind(address).await.unwrap();
    let pki = tls_peer::Pki::new();
    let other = tls_peer::Pki::new();
    let tls = TcTlsConfig::new(
        vec![pki.root.clone()],
        vec![pki.server_certificate.clone()],
        pki.server_key.clone(),
    )
    .unwrap();
    let serving = server.clone();
    let service = tokio::spawn(async move { serving.serve_tls(listener, tls, stop_rx).await });
    let before: i64 = sqlx::query_scalar("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
        .fetch_one(&pool)
        .await
        .unwrap();
    // 明文、错误客户端 CA、服务端根和 SAN 均不得成为原生注册。
    assert_no_native_registration(TcpStream::connect(address).await.unwrap()).await;
    let foreign = other.client_with_roots("seata.example.test", pki.root.clone());
    if let Ok(connection) =
        TcpConnection::connect_tls(address, tls_peer::config(Duration::from_secs(2)), &foreign)
            .await
    {
        assert!(connection
            .handle()
            .request(registration(TM_SECRET), Duration::from_secs(2))
            .await
            .is_err());
        connection.shutdown().await.unwrap();
    }
    for client in [
        pki.client("incorrect.example.test"),
        pki.client_with_roots("seata.example.test", other.root.clone()),
    ] {
        assert!(TcpConnection::connect_tls(
            address,
            tls_peer::config(Duration::from_secs(2)),
            &client
        )
        .await
        .is_err());
    }
    let mut roots = RootCertStore::empty();
    roots.add(CertificateDer::from(pki.root.clone())).unwrap();
    let provider = Arc::new(rustls::crypto::ring::default_provider());
    let anonymous = ClientConfig::builder_with_provider(provider.clone())
        .with_protocol_versions(&[&rustls::version::TLS13])
        .unwrap()
        .with_root_certificates(roots.clone())
        .with_no_client_auth();
    let stream = TcpStream::connect(address).await.unwrap();
    if let Ok(stream) = TlsConnector::from(Arc::new(anonymous))
        .connect(ServerName::try_from("seata.example.test").unwrap(), stream)
        .await
    {
        assert_no_native_registration(stream).await;
    }
    let old = ClientConfig::builder_with_provider(provider)
        .with_protocol_versions(&[&rustls::version::TLS12])
        .unwrap()
        .with_root_certificates(roots)
        .with_client_auth_cert(
            vec![CertificateDer::from(pki.client_certificate.clone())],
            PrivateKeyDer::try_from(pki.client_key.clone()).unwrap(),
        )
        .unwrap();
    assert!(TlsConnector::from(Arc::new(old))
        .connect(
            ServerName::try_from("seata.example.test").unwrap(),
            TcpStream::connect(address).await.unwrap()
        )
        .await
        .is_err());
    let mut stalled = TcpStream::connect(address).await.unwrap();
    let mut byte = [0; 1];
    assert_eq!(
        tokio::time::timeout(Duration::from_secs(3), stalled.read(&mut byte))
            .await
            .unwrap()
            .unwrap(),
        0
    );
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
            .fetch_one(&pool)
            .await
            .unwrap(),
        before
    );
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT COUNT(*) FROM seata_rs_tc_global_v1")
            .fetch_one(&pool)
            .await
            .unwrap(),
        0
    );
    assert_eq!(server.registered_channels().unwrap(), 0);
    // TLS 证书不代替应用授权，持有可信证书但错误秘密也不能注册。
    let bad = TcpConnection::connect_tls(
        address,
        tls_peer::config(Duration::from_secs(2)),
        &pki.client("seata.example.test"),
    )
    .await
    .unwrap();
    let reply = bad
        .handle()
        .request(
            registration("incorrect-application-secret"),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    assert!(
        matches!(reply.body,Some(Message::RegisterTMResponse(response)) if !response.identified)
    );
    bad.shutdown().await.unwrap();
    let tm = TransactionManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new(
            "1.1.0".into(),
            "tls-tm".into(),
            "tls-group".into(),
            Some(TM_SECRET.into()),
        )
        .unwrap(),
    )
    .transport_tls(pki.client("seata.example.test"))
    .request_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let path = PathBuf::from(std::env::var("SEATA_TC_RM_JOURNAL").unwrap());
    let journal_options = JournalOptions::new(16, 1048576, 65536, 16).unwrap();
    let resource = rm_fixture::resource();
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    catalog.register(resource.clone()).unwrap();
    let rm = ResourceManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new(
            "1.1.0".into(),
            "tls-rm".into(),
            "tls-group".into(),
            Some(RM_SECRET.into()),
        )
        .unwrap(),
        catalog,
        FileBranchStore::open(path.clone(), journal_options)
            .await
            .unwrap(),
    )
    .transport_tls(pki.client("seata.example.test"))
    .request_timeout(Duration::from_secs(3))
    .callback_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let transaction = TransactionConfig::builder("TC mTLS".into())
        .transaction_timeout(Duration::from_secs(60))
        .build()
        .unwrap();
    let mut identities = Vec::new();
    for (key, phase) in [
        ("orders:tls-commit", BranchPhase::Commit),
        ("orders:tls-rollback", BranchPhase::Rollback),
    ] {
        let mut global = tm.begin(&transaction).await.unwrap();
        let xid = global.xid().to_string();
        let branch = rm
            .client()
            .branch_register_with_receipt(BranchRegisterRequest {
                xid: Some(xid.clone()),
                branch_type: BranchType::At,
                resource_id: Some("mysql://exact-resource".into()),
                lock_key: Some(key.into()),
                application_data: Some("original-tls-context".into()),
            })
            .await
            .unwrap();
        let expected = if phase == BranchPhase::Commit {
            assert!(
                matches!(global.commit().await.unwrap(), TransactionCompletion::Observed{outcome,..} if outcome.status()==GlobalStatus::Committed)
            );
            GlobalStatus::Committed
        } else {
            assert!(
                matches!(global.rollback().await.unwrap(), TransactionCompletion::Observed{outcome,..} if outcome.status()==GlobalStatus::Rollbacked)
            );
            GlobalStatus::Rollbacked
        };
        assert_eq!(
            store.load_global(&xid).await.unwrap().unwrap().0.status(),
            expected
        );
        assert!(store.load_branches(&xid).await.unwrap().is_empty());
        identities.push((
            BranchIdentity::new(
                xid,
                branch.identity().branch_id(),
                ResourceKey::new(BranchType::At, "mysql://exact-resource".into()).unwrap(),
                Some("original-tls-context".into()),
            )
            .unwrap(),
            phase,
        ));
    }
    assert_eq!(resource.actions.load(Ordering::SeqCst), 2);
    tm.shutdown().await.unwrap();
    rm.shutdown().await.unwrap();
    // 停止必须取消仍在握手中的连接，不能等待其预算耗尽。
    let mut roots = RootCertStore::empty();
    roots.add(CertificateDer::from(pki.root.clone())).unwrap();
    let client =
        ClientConfig::builder_with_provider(Arc::new(rustls::crypto::ring::default_provider()))
            .with_protocol_versions(&[&rustls::version::TLS13])
            .unwrap()
            .with_root_certificates(roots)
            .with_client_auth_cert(
                vec![CertificateDer::from(pki.client_certificate.clone())],
                PrivateKeyDer::try_from(pki.client_key.clone()).unwrap(),
            )
            .unwrap();
    let mut handshake = rustls::ClientConnection::new(
        Arc::new(client),
        ServerName::try_from("seata.example.test").unwrap(),
    )
    .unwrap();
    let mut hello = Vec::new();
    handshake.write_tls(&mut hello).unwrap();
    let mut pending = TcpStream::connect(address).await.unwrap();
    pending.write_all(&hello).await.unwrap();
    let mut first_byte = [0; 1];
    // 收到服务端 flight 证明该连接已被接受且正在等待客户端握手完成。
    assert_eq!(
        tokio::time::timeout(Duration::from_millis(500), pending.read(&mut first_byte))
            .await
            .unwrap()
            .unwrap(),
        1
    );
    stop_tx.send(true).unwrap();
    tokio::time::timeout(Duration::from_millis(500), service)
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    assert_eq!(server.registered_channels().unwrap(), 0);
    let journal = FileBranchStore::open(path, journal_options).await.unwrap();
    for (identity, phase) in &identities {
        assert_eq!(
            journal
                .lease(identity.clone(), *phase)
                .await
                .unwrap()
                .state(),
            Some(BranchRecordState::Completed)
        );
    }
    println!(
        "TC_MTLS_MANIFEST {}",
        serde_json::json!({"globals":identities.iter().map(|(identity,_)|identity.xid()).collect::<Vec<_>>(),"resource_actions":2,"before_id":before,"rejected_peer_ids":0})
    );
    drop(journal);
    pool.close().await;
    println!("TC_MTLS_CERT_REJECTION_BEFORE_IDS_FORMAL_TM_RM_CALLBACK_SHUTDOWN_VERIFIED");
}
