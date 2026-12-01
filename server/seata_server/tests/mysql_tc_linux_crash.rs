//! Linux 实际 SIGKILL 后原决议、原 RM 日志和原分支恢复。
#![cfg(all(feature = "tls", unix))]
#![allow(clippy::unwrap_used)]
use seata_protocol::{transaction::BranchRegisterRequest, BranchType, GlobalStatus};
use seata_rm::{
    BranchPhase, BranchRecordState, FileBranchStore, JournalOptions, ResourceCatalog,
    ResourceManager,
};
use seata_server::{MySqlTransactionStore, TransactionStore};
use seata_tm::{TmError, TmOperation, TransactionConfig, TransactionManager};
use seata_transport::RegistrationIdentity;
use sha2::{Digest, Sha256};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{
    path::PathBuf,
    process::Command,
    sync::{atomic::Ordering, Arc},
    time::Duration,
};
#[path = "support/host_fixture.rs"]
mod fixture;
#[path = "support/tc_child.rs"]
mod process;
#[path = "../../../crates/seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;
#[tokio::test]
#[ignore = "requires exclusively owned empty MySQL, GNU TC process and actual SIGKILL"]
async fn killed_tc_preserves_original_decision_and_recovers_same_branch_without_reapplying_resource(
) {
    let port = std::env::var("SEATA_TC_STORE_MYSQL_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    drop(listener);
    let fixture = fixture::Fixture::new(port, address);
    let config = fixture.config();
    let executable = fixture.executable();
    assert!(Command::new(&executable)
        .arg("migrate-fresh")
        .arg(&config)
        .output()
        .unwrap()
        .status
        .success());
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
    let store = MySqlTransactionStore::new(pool.clone());
    let mut child = process::TcChild::start(&executable, &config);
    child.ready();
    let tm = TransactionManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new(
            "1.1.0".into(),
            "host-tm".into(),
            "host-group".into(),
            Some("owned-tc-host-tm-secret".into()),
        )
        .unwrap(),
    )
    .transport_tls(fixture.pki.client("seata.example.test"))
    .request_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let mut resource = rm_fixture::resource();
    Arc::get_mut(&mut resource).unwrap().pause = true;
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    catalog.register(resource.clone()).unwrap();
    let path = PathBuf::from(std::env::var("SEATA_TC_RM_JOURNAL").unwrap());
    let journal_options = JournalOptions::new(16, 1048576, 65536, 16).unwrap();
    let rm = ResourceManager::builder(
        rm_fixture::settings(address),
        RegistrationIdentity::new(
            "1.1.0".into(),
            "host-rm".into(),
            "host-group".into(),
            Some("owned-tc-host-rm-secret".into()),
        )
        .unwrap(),
        catalog,
        FileBranchStore::open(path.clone(), journal_options)
            .await
            .unwrap(),
    )
    .transport_tls(fixture.pki.client("seata.example.test"))
    .request_timeout(Duration::from_secs(3))
    .callback_timeout(Duration::from_secs(10))
    .build()
    .unwrap();
    let transaction = TransactionConfig::builder("TC GNU crash".into())
        .transaction_timeout(Duration::from_secs(60))
        .build()
        .unwrap();
    let mut global = tm.begin(&transaction).await.unwrap();
    let xid = global.xid().as_str().to_owned();
    let registered = rm
        .client()
        .branch_register_with_receipt(BranchRegisterRequest {
            xid: Some(xid.clone()),
            branch_type: BranchType::At,
            resource_id: Some("mysql://exact-resource".into()),
            lock_key: Some("orders:tc-crash".into()),
            application_data: Some("original-crash-context".into()),
        })
        .await
        .unwrap();
    let identity = registered.identity().clone();
    {
        let finishing = global.commit();
        tokio::pin!(finishing);
        tokio::select! {_=tokio::time::sleep(Duration::from_secs(3))=>panic!("RM callback not entered"),_=resource.entered.notified()=>{},result=&mut finishing=>panic!("unexpected completion {result:?}")}
        let pending = store.load_global(&xid).await.unwrap().unwrap();
        assert_eq!(pending.0.status(), GlobalStatus::Committing);
        assert_eq!(pending.1, 3);
        assert_eq!(store.load_branches(&xid).await.unwrap().len(), 1);
        assert_eq!(
            sqlx::query_scalar::<_, i64>("SELECT COUNT(*) FROM seata_rs_tc_row_lock_v1")
                .fetch_one(&pool)
                .await
                .unwrap(),
            1
        );
        child.kill_now();
        let pending = store.load_global(&xid).await.unwrap().unwrap();
        assert_eq!(pending.0.status(), GlobalStatus::Committing);
        assert_eq!(pending.1, 3);
        let error = tokio::time::timeout(Duration::from_secs(3), &mut finishing)
            .await
            .unwrap()
            .unwrap_err();
        assert!(
            matches!(error,TmError::UnknownOutcome {operation:TmOperation::Commit,xid:Some(ref original),..} if original.as_str()==xid)
        );
    }
    // 原 RM 保持运行，完成原资源动作；TC 丢失回复不允许重新执行业务动作。
    resource.release.notify_one();
    let mut reopened = process::TcChild::start(&executable, &config);
    reopened.ready();
    let deadline = tokio::time::Instant::now() + Duration::from_secs(10);
    loop {
        if store.load_global(&xid).await.unwrap().unwrap().0.status() == GlobalStatus::Committed {
            break;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "same branch did not recover"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    assert!(store.load_branches(&xid).await.unwrap().is_empty());
    assert_eq!(resource.actions.load(Ordering::SeqCst), 1);
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT COUNT(*) FROM seata_rs_tc_row_lock_v1")
            .fetch_one(&pool)
            .await
            .unwrap(),
        0
    );
    drop(global);
    tm.shutdown().await.unwrap();
    rm.shutdown().await.unwrap();
    reopened.stop();
    assert!(std::net::TcpListener::bind(address).is_ok());
    let journal = FileBranchStore::open(path, journal_options).await.unwrap();
    assert_eq!(
        journal
            .lease(identity.clone(), BranchPhase::Commit)
            .await
            .unwrap()
            .state(),
        Some(BranchRecordState::Completed)
    );
    drop(journal);
    fixture.export_runtime();
    println!(
        "TC_LINUX_CRASH_MANIFEST {}",
        serde_json::json!({"xid":xid,"branch_id":identity.branch_id(),"pending_revision":3,"resource_actions":1,"signal":9,"tm_unknown_outcome":true,"binary_sha256":format!("{:x}",Sha256::digest(std::fs::read(&executable).unwrap()))})
    );
    pool.close().await;
    println!("TC_GNU_SIGKILL_ORIGINAL_DECISION_UNKNOWN_TM_SAME_RM_JOURNAL_RECOVERY_VERIFIED");
}
