//! 原 TC 与独立 RM 宿主的真实 Pending、Undo 摘要拒绝及同分支继续完成。
#![cfg(feature = "experimental_changed_commit")]
#![allow(clippy::unwrap_used)]
#[path = "support/least_privilege_writer.rs"]
mod least_privilege_writer;
#[path = "../../seata_orm_rbatis/tests/support/owned_mysql.rs"]
mod owned_mysql;
mod support;
use rbatis::executor::Executor;
use seata_at::MySqlJdbcProfile;
use seata_db_mysql::{MySqlDataSource, MySqlDataSourceManager, MySqlOptions};
use seata_orm_rbatis::RbatisMySqlExecutor;
use seata_protocol::GlobalStatus;
use seata_rm::{
    BranchPhase, BranchRecordState, BranchResource, FileBranchStore, JournalOptions,
    ResourceCatalog, ResourceManager,
};
use seata_tm::{TransactionConfig, TransactionManager};
use seata_transport::RegistrationIdentity;
use sha2::{Digest, Sha256};
use sqlx::Connection;
use std::{
    path::{Path, PathBuf},
    sync::Arc,
    time::Duration,
};
use tokio::time::{sleep, Instant};

fn save(out: &Path, name: &str, value: serde_json::Value) {
    std::fs::write(out.join(name), serde_json::to_vec_pretty(&value).unwrap()).unwrap();
}
async fn signal(out: &Path, name: &str) {
    let deadline = Instant::now() + Duration::from_secs(120);
    while !out.join(name).exists() {
        assert!(
            Instant::now() < deadline,
            "missing host recovery signal {name}"
        );
        sleep(Duration::from_millis(20)).await;
    }
}
fn options() -> JournalOptions {
    JournalOptions::new(128, 8388608, 65536, 16).unwrap()
}

#[tokio::test]
#[ignore = "requires owned original Java TC, MySQL and real normal-feature host processes"]
async fn original_tc_retries_same_branch_after_host_crash_and_undo_restore() {
    tokio::time::timeout(Duration::from_secs(300), run())
        .await
        .unwrap();
}

async fn run() {
    let out = PathBuf::from(std::env::var("SEATA_HOST_RECOVERY_OUT").unwrap());
    let journal_path = std::env::var_os("SEATA_HOST_RECOVERY_JOURNAL")
        .map(PathBuf::from)
        .unwrap_or_else(|| out.join("branches.log"));
    assert!(out.is_absolute());
    let commit = std::env::var("SEATA_HOST_RECOVERY_DIRECTION").unwrap() == "commit";
    let phase = if commit {
        BranchPhase::Commit
    } else {
        BranchPhase::Rollback
    };
    let mut admin = owned_mysql::admin().await;
    let mut barrier_admin = owned_mysql::admin().await;
    let mut log_probe_admin = owned_mysql::admin().await;
    let database_options = if let Some(folder) = std::env::var_os("SEATA_HOST_RECOVERY_MYSQL_TLS") {
        let folder = PathBuf::from(folder);
        let user =
            std::env::var("SEATA_HOST_RECOVERY_MYSQL_USER").unwrap_or_else(|_| "root".into());
        let options = MySqlOptions::new(
            "127.0.0.1".into(),
            std::env::var("SEATA_MYSQL_PORT").unwrap().parse().unwrap(),
            user.clone(),
            std::env::var("SEATA_MYSQL_PASSWORD").unwrap(),
            std::env::var("SEATA_MYSQL_DATABASE").unwrap(),
        )
        .unwrap();
        if user != "root" {
            assert_eq!(user, "host_tls_writer");
            options
                .with_tls_client_identity_pem(
                    std::fs::read(folder.join("client.pem")).unwrap(),
                    std::fs::read(folder.join("client.key.pem")).unwrap(),
                )
                .unwrap()
        } else {
            options
        }
        .with_tls_ca_pem(std::fs::read(folder.join("ca.pem")).unwrap())
        .unwrap()
    } else {
        owned_mysql::options(None)
    };
    let source = MySqlDataSource::connect(
        database_options
            .with_java_tc_mysql_db_lock_profile()
            .require_at_jdbc_profile_binding()
            .operation_timeout(Duration::from_secs(20))
            .unwrap(),
    )
    .await
    .unwrap();
    let manager = Arc::new(
        MySqlDataSourceManager::new(source.clone(), MySqlJdbcProfile::Connector8Default).unwrap(),
    );
    let endpoint = std::env::var("SEATA_RM_ENDPOINT").unwrap().parse().unwrap();
    let identity = RegistrationIdentity::new(
        "1.1.0".into(),
        "rm-host-rust".into(),
        "cross_lock".into(),
        None,
    )
    .unwrap();
    let tm_builder = TransactionManager::builder(support::connection(endpoint), identity.clone())
        .request_timeout(Duration::from_secs(20));
    #[cfg(feature = "tls")]
    let tls = std::env::var_os("SEATA_HOST_RECOVERY_TLS").map(|folder| {
        let folder = PathBuf::from(folder);
        seata_transport::TlsClientConfig::new(
            "seata.example.test".into(),
            vec![std::fs::read(folder.join("root.der")).unwrap()],
            vec![std::fs::read(folder.join("client.der")).unwrap()],
            std::fs::read(folder.join("client.key.der")).unwrap(),
        )
        .unwrap()
    });
    #[cfg(feature = "tls")]
    let tm_builder = if let Some(tls) = &tls {
        tm_builder.transport_tls(tls.clone())
    } else {
        tm_builder
    };
    #[cfg(not(feature = "tls"))]
    assert!(
        std::env::var_os("SEATA_HOST_RECOVERY_TLS").is_none(),
        "TLS fixture requires TLS feature"
    );
    let tm = tm_builder.build().unwrap();
    let catalog = ResourceCatalog::new(1, 32767).unwrap();
    catalog.register(manager.clone()).unwrap();
    let store = FileBranchStore::open(journal_path.clone(), options())
        .await
        .unwrap();
    let rm_builder =
        ResourceManager::builder(support::connection(endpoint), identity, catalog, store)
            .request_timeout(Duration::from_secs(20))
            .callback_timeout(Duration::from_secs(20));
    #[cfg(feature = "tls")]
    let rm_builder = if let Some(tls) = tls {
        rm_builder.transport_tls(tls)
    } else {
        rm_builder
    };
    let rm = rm_builder.build().unwrap();
    #[cfg(feature = "tls")]
    if std::env::var_os("SEATA_HOST_RECOVERY_TLS").is_some() {
        let binding = tm.peer_trust_binding().unwrap();
        use std::fmt::Write;
        let mut encoded = String::with_capacity(64);
        for byte in binding {
            write!(&mut encoded, "{byte:02x}").unwrap();
        }
        save(
            &out,
            "producer-tls.json",
            serde_json::json!({"mutual_tls":true,"peer_trust_binding":encoded}),
        );
    }
    sqlx::raw_sql("DROP TABLE IF EXISTS rm_host_records; CREATE TABLE rm_host_records(id INT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB; INSERT INTO rm_host_records VALUES(1,10)")
        .execute(&mut admin).await.unwrap();
    if std::env::var_os("SEATA_HOST_RECOVERY_MYSQL_USER").is_some() {
        least_privilege_writer::verify(&source, &mut admin, &out).await;
    }
    let cfg = TransactionConfig::builder("rm-host-recovery".into())
        .transaction_timeout(Duration::from_secs(180))
        .build()
        .unwrap();
    let mut global = tm.begin(&cfg).await.unwrap();
    let xid = global.xid().clone();
    let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let result = executor
        .exec(
            "UPDATE rm_host_records SET v = ? WHERE id = ?",
            vec![rbs::Value::I32(11), rbs::Value::I32(1)],
        )
        .await
        .unwrap();
    assert_eq!(result.rows_affected, 1);
    assert_eq!(
        sqlx::query_scalar::<_, i32>("SELECT v FROM rm_host_records WHERE id=1")
            .fetch_one(&mut admin)
            .await
            .unwrap(),
        10
    );
    let receipt = manager
        .prepare_transaction(
            executor.into_transaction(),
            &rm.client(),
            xid.as_str(),
            None,
        )
        .await
        .unwrap()
        .lock_commit_preconditions()
        .await
        .unwrap()
        .commit_changed_and_report(&manager, &rm.client())
        .await
        .unwrap();
    let branch_identity = receipt.identity().clone();
    let branch = branch_identity.branch_id();
    let lock = receipt.lock_key().map(str::to_owned);
    drop(receipt);
    let witness:(Vec<u8>,Vec<u8>,u8,u8)=sqlx::query_as("SELECT u.rollback_info,b.undo_sha256,b.first_phase_committed,b.jdbc_profile FROM undo_log u JOIN seata_rs_at_branch_v1 b ON b.xid=CAST(u.xid AS BINARY) AND b.branch_id=u.branch_id WHERE u.xid=? AND u.branch_id=? AND u.log_status=0")
        .bind(xid.as_str()).bind(branch).fetch_one(&mut admin).await.unwrap();
    assert_eq!(Sha256::digest(&witness.0).to_vec(), witness.1);
    assert_eq!((witness.2, witness.3), (1, 1));
    std::fs::write(out.join("original.undo.json"), &witness.0).unwrap();
    rm.shutdown().await.unwrap();
    let mut barrier = barrier_admin.begin().await.unwrap();
    let locked: i64 = sqlx::query_scalar(
        "SELECT branch_id FROM seata_rs_at_branch_v1 WHERE xid=? AND branch_id=? FOR UPDATE",
    )
    .bind(xid.as_str().as_bytes())
    .bind(branch)
    .fetch_one(&mut *barrier)
    .await
    .unwrap();
    assert_eq!(locked, branch);
    save(
        &out,
        "phase-held.json",
        serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"resource":manager.key().resource_id(),"lock":lock,
        "affected_rows":1,"value":11,"checksum":format!("{:x}",Sha256::digest(&witness.0)),"initial_rm_closed":true,"barrier_locked":true}),
    );
    let end = async {
        signal(&out, "end.request").await;
        save(
            &out,
            "end-started.json",
            serde_json::json!({"xid":xid.as_str(),"direction":if commit{"commit"}else{"rollback"},"attempts":1}),
        );
        let result = if commit {
            global.commit().await
        } else {
            global.rollback().await
        };
        let unknown = match result {
            Ok(_) => false,
            Err(error) => {
                assert!(
                    error.is_unknown_outcome(),
                    "unexpected end failure {error:?}"
                );
                true
            }
        };
        save(
            &out,
            "end-result.json",
            serde_json::json!({"xid":xid.as_str(),"attempts":1,"unknown":unknown}),
        );
    };
    let coordinate = async {
        signal(&out, "host-one-stopped").await;
        let store = FileBranchStore::open(journal_path.clone(), options())
            .await
            .unwrap();
        let lease = store.lease(branch_identity.clone(), phase).await.unwrap();
        assert_eq!(lease.state(), Some(BranchRecordState::Pending));
        drop(lease);
        assert_eq!(store.metrics_sampler().snapshot(phase).journal_pending, 1);
        save(
            &out,
            "pending-reopened.json",
            serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"state":"Pending","pending":1}),
        );
        drop(store);
        std::fs::copy(&journal_path, out.join("pending-journal.bin")).unwrap();
        barrier.rollback().await.unwrap();
        let mut altered = witness.0.clone();
        altered.push(b' ');
        let update = sqlx::query(
            "UPDATE undo_log SET rollback_info=? WHERE xid=? AND branch_id=? AND log_status=0",
        )
        .bind(&altered)
        .bind(xid.as_str())
        .bind(branch)
        .execute(&mut admin)
        .await
        .unwrap();
        assert_eq!(update.rows_affected(), 1);
        std::fs::write(out.join("tampered-undo.bin"), &altered).unwrap();
        let log_probe_barrier = if std::env::var_os("SEATA_HOST_LOG_CAPACITY_PROBE").is_some() {
            let mut transaction = log_probe_admin.begin().await.unwrap();
            sqlx::query("SELECT branch_id FROM seata_rs_at_branch_v1 WHERE xid=? AND branch_id=? FOR UPDATE")
                .bind(xid.as_str().as_bytes()).bind(branch).fetch_one(&mut *transaction).await.unwrap();
            Some(transaction)
        } else {
            None
        };
        save(
            &out,
            "tampered.json",
            serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"sha256":format!("{:x}",Sha256::digest(&altered)),"valid_json":serde_json::from_slice::<serde_json::Value>(&altered).is_ok()}),
        );
        if let Some(transaction) = log_probe_barrier {
            save(
                &out,
                "log-probe-barrier.json",
                serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"locked":true}),
            );
            signal(&out, "capacity-host-ready").await;
            transaction.rollback().await.unwrap();
            save(
                &out,
                "log-probe-released.json",
                serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"released":true}),
            );
        }
        signal(&out, "restore.request").await;
        let update = sqlx::query(
            "UPDATE undo_log SET rollback_info=? WHERE xid=? AND branch_id=? AND log_status=0",
        )
        .bind(&witness.0)
        .bind(xid.as_str())
        .bind(branch)
        .execute(&mut admin)
        .await
        .unwrap();
        assert_eq!(update.rows_affected(), 1);
        save(
            &out,
            "restored.json",
            serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"sha256":format!("{:x}",Sha256::digest(&witness.0))}),
        );
    };
    tokio::join!(end, coordinate);
    let deadline = Instant::now() + Duration::from_secs(60);
    while tm.get_status(&xid).await.unwrap().status() != GlobalStatus::Finished {
        assert!(
            Instant::now() < deadline,
            "TC did not finish original branch"
        );
        sleep(Duration::from_millis(50)).await;
    }
    let value: i32 = sqlx::query_scalar("SELECT v FROM rm_host_records WHERE id=1")
        .fetch_one(&mut admin)
        .await
        .unwrap();
    assert_eq!(value, if commit { 11 } else { 10 });
    save(
        &out,
        "finished.json",
        serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"value":value,"tc_status":"Finished"}),
    );
    signal(&out, "host-two-stopped").await;
    let store = FileBranchStore::open(journal_path.clone(), options())
        .await
        .unwrap();
    let lease = store.lease(branch_identity, phase).await.unwrap();
    assert_eq!(lease.state(), Some(BranchRecordState::Completed));
    drop(lease);
    let metrics = store.metrics_sampler().snapshot(phase);
    assert_eq!((metrics.journal_pending, metrics.journal_completed), (0, 1));
    drop(store);
    save(
        &out,
        "completed-reopened.json",
        serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"state":"Completed","pending":0,"completed":1}),
    );
    drop(global);
    tm.shutdown().await.unwrap();
    source.close().await.unwrap();
}
