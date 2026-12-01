//! 实际独立 TC 二进制、数据库初始化和后台恢复的端到端验收。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
use seata_protocol::{transaction::BranchRegisterRequest, BranchType, GlobalStatus};
use seata_rm::{FileBranchStore, JournalOptions, ResourceCatalog, ResourceManager};
use seata_server::{MySqlTransactionStore, TransactionStore};
use seata_tm::{TransactionCompletion, TransactionConfig, TransactionManager};
use seata_transport::RegistrationIdentity;
use sha2::{Digest, Sha256};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::Ordering,
    time::Duration,
};
#[path = "support/host_fixture.rs"]
mod fixture;
#[path = "support/tc_child.rs"]
mod process;
#[path = "../../../crates/seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;
fn command(executable: &Path, action: &str, config: &Path, success: bool) {
    let mut command = Command::new(executable);
    command.arg(action).arg(config);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let output = command.output().unwrap();
    assert_eq!(
        output.status.success(),
        success,
        "{}",
        String::from_utf8_lossy(&output.stdout)
    );
    assert!(output.stderr.is_empty());
    let text = String::from_utf8(output.stdout).unwrap();
    assert!(
        !text.contains("owned-tc-host")
            && !text.contains("tc-store-owned-fixture-only")
            && !text.contains("server.key")
    );
}
#[tokio::test]
#[ignore = "requires exclusively owned empty MySQL and actual independent mTLS TC process"]
async fn independent_tc_process_initializes_runs_recovers_stops_and_reopens_original_database() {
    let port = std::env::var("SEATA_TC_STORE_MYSQL_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    drop(listener);
    let fixture = fixture::Fixture::new(port, address);
    let config = fixture.config();
    let owned_executable = fixture.executable();
    let exe = owned_executable.as_path();
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(port)
        .database("tc_store")
        .username("root")
        .password("tc-store-owned-fixture-only")
        .ssl_mode(MySqlSslMode::Disabled);
    let pool = MySqlPoolOptions::new()
        .max_connections(8)
        .connect_with(options)
        .await
        .unwrap();
    command(exe, "check", &config, true);
    // run 不得在空库静默迁移。
    command(exe, "run", &config, false);
    assert_eq!(
        sqlx::query_scalar::<_, i64>(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"
        )
        .fetch_one(&pool)
        .await
        .unwrap(),
        0
    );
    command(exe, "migrate-fresh", &config, true);
    command(exe, "migrate-fresh", &config, false);
    sqlx::query("UPDATE seata_rs_tc_host_schema_v1 SET version=2 WHERE singleton=1")
        .execute(&pool)
        .await
        .unwrap();
    command(exe, "run", &config, false);
    sqlx::query("UPDATE seata_rs_tc_host_schema_v1 SET version=1 WHERE singleton=1")
        .execute(&pool)
        .await
        .unwrap();
    let mut child = process::TcChild::start(exe, &config);
    let event = child.ready();
    assert_eq!(event["address"], address.to_string());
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
    let resource = rm_fixture::resource();
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    catalog.register(resource.clone()).unwrap();
    let journal = PathBuf::from(std::env::var("SEATA_TC_RM_JOURNAL").unwrap());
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
        FileBranchStore::open(
            journal,
            JournalOptions::new(16, 1048576, 65536, 16).unwrap(),
        )
        .await
        .unwrap(),
    )
    .transport_tls(fixture.pki.client("seata.example.test"))
    .request_timeout(Duration::from_secs(3))
    .callback_timeout(Duration::from_secs(3))
    .build()
    .unwrap();
    let store = MySqlTransactionStore::new(pool.clone());
    let mut globals = Vec::new();
    for (name, timeout) in [("host-commit", 60000), ("host-timeout", 250)] {
        let transaction_config = TransactionConfig::builder(name.into())
            .transaction_timeout(Duration::from_millis(timeout))
            .build()
            .unwrap();
        let mut global = tm.begin(&transaction_config).await.unwrap();
        let xid = global.xid().as_str().to_owned();
        rm.client()
            .branch_register_with_receipt(BranchRegisterRequest {
                xid: Some(xid.clone()),
                branch_type: BranchType::At,
                resource_id: Some("mysql://exact-resource".into()),
                lock_key: Some(format!("orders:{name}")),
                application_data: Some("original-host-context".into()),
            })
            .await
            .unwrap();
        if name == "host-commit" {
            assert!(
                matches!(global.commit().await.unwrap(),TransactionCompletion::Observed{outcome,..} if outcome.status()==GlobalStatus::Committed)
            );
        } else {
            let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
            loop {
                if store.load_global(&xid).await.unwrap().unwrap().0.status()
                    == GlobalStatus::TimeoutRollbacked
                {
                    break;
                }
                assert!(
                    tokio::time::Instant::now() < deadline,
                    "background timeout did not finish"
                );
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
        }
        globals.push(xid);
    }
    assert_eq!(resource.actions.load(Ordering::SeqCst), 2);
    tm.shutdown().await.unwrap();
    rm.shutdown().await.unwrap();
    child.stop();
    let next: i64 = sqlx::query_scalar("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
        .fetch_one(&pool)
        .await
        .unwrap();
    command(exe, "migrate-fresh", &config, false);
    assert_eq!(
        sqlx::query_scalar::<_, i64>("SELECT next_id FROM seata_rs_tc_id_v1 WHERE slot=1")
            .fetch_one(&pool)
            .await
            .unwrap(),
        next
    );
    let mut reopened = process::TcChild::start(exe, &config);
    reopened.ready();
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
    .build()
    .unwrap();
    let transaction_config = TransactionConfig::builder("host-reopened".into())
        .transaction_timeout(Duration::from_secs(60))
        .build()
        .unwrap();
    let mut global = tm.begin(&transaction_config).await.unwrap();
    let xid = global.xid().as_str().to_owned();
    assert!(xid.rsplit(':').next().unwrap().parse::<i64>().unwrap() >= next);
    assert!(
        matches!(global.commit().await.unwrap(),TransactionCompletion::Observed{outcome,..} if outcome.status()==GlobalStatus::Committed)
    );
    drop(global);
    globals.push(xid);
    tm.shutdown().await.unwrap();
    // 删除独占验收库的调度表注入真实后台数据库错误，宿主必须失败退出并关闭监听。
    let tasks: Vec<(Vec<u8>, u8, u8, u32, i64, u64)> = sqlx::query_as(
        "SELECT xid,kind,state,attempts,next_attempt_ms,last_revision FROM seata_rs_tc_retry_v1",
    )
    .fetch_all(&pool)
    .await
    .unwrap();
    sqlx::raw_sql("DROP TABLE seata_rs_tc_retry_v1")
        .execute(&pool)
        .await
        .unwrap();
    reopened.expect_failure();
    assert!(std::net::TcpListener::bind(address).is_ok());
    // 操作者恢复原任务字节；宿主自身没有重建表或任务。
    sqlx::raw_sql(include_str!("../migrations/003_retry_schedule.sql"))
        .execute(&pool)
        .await
        .unwrap();
    for (xid, kind, state, attempts, due, revision) in tasks {
        sqlx::query("INSERT INTO seata_rs_tc_retry_v1 VALUES(?,?,?,?,?,?)")
            .bind(xid)
            .bind(kind)
            .bind(state)
            .bind(attempts)
            .bind(due)
            .bind(revision)
            .execute(&pool)
            .await
            .unwrap();
    }
    let mut restored = process::TcChild::start(exe, &config);
    restored.ready();
    restored.stop();
    assert!(std::net::TcpListener::bind(address).is_ok());
    #[cfg(unix)]
    for signal in ["TERM", "INT"] {
        let mut child = process::TcChild::start(exe, &config);
        child.ready();
        child.stop_signal(signal);
        assert!(std::net::TcpListener::bind(address).is_ok());
    }
    fixture.export_runtime();
    println!(
        "TC_HOST_MANIFEST {}",
        serde_json::json!({"globals":globals,"before_reopen_id":next,"background_failure_rejected":true,"resource_actions":2,"binary_sha256":format!("{:x}",Sha256::digest(std::fs::read(exe).unwrap()))})
    );
    pool.close().await;
    println!("TC_HOST_REAL_PROCESS_MIGRATION_FORMAL_TLS_TM_RM_TIMEOUT_STOP_REOPEN_VERIFIED");
}
