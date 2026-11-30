//! 原 Java 参与者与 Rust Launcher/RM 在同一原 XID 中提交或整体补偿。
#![cfg(feature = "experimental_changed_commit")]
#![allow(clippy::unwrap_used, dead_code)]
#[path = "../../seata_orm_rbatis/tests/support/owned_mysql.rs"]
mod owned_mysql;
mod support;
use rbatis::executor::Executor;
use seata_at::MySqlJdbcProfile;
use seata_db_mysql::{MySqlDataSource, MySqlDataSourceManager};
use seata_orm_rbatis::RbatisMySqlExecutor;
use seata_protocol::GlobalStatus;
use seata_rm::{BranchResource, FileBranchStore, JournalOptions, ResourceCatalog, ResourceManager};
use seata_tm::{
    GlobalTransactionRole, HttpXidPropagation, RootContext, TransactionConfig, TransactionManager,
};
use seata_transport::RegistrationIdentity;
use sha2::{Digest, Sha256};
use std::{
    path::{Path, PathBuf},
    sync::Arc,
    time::Duration,
};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::time::{sleep, Instant};

fn save(out: &Path, name: &str, value: serde_json::Value) {
    let temporary = out.join(format!("{name}.tmp"));
    std::fs::write(&temporary, serde_json::to_vec_pretty(&value).unwrap()).unwrap();
    std::fs::rename(temporary, out.join(name)).unwrap();
}
async fn signal(out: &Path, name: &str) {
    let deadline = Instant::now() + Duration::from_secs(120);
    while !out.join(name).exists() {
        assert!(
            Instant::now() < deadline,
            "missing original global signal {name}"
        );
        sleep(Duration::from_millis(20)).await;
    }
}

#[tokio::test]
#[ignore = "requires original Java participant/TC; native_java_rust_http_global.py"]
async fn original_java_and_rust_share_global_over_http() {
    tokio::time::timeout(Duration::from_secs(240), run())
        .await
        .unwrap();
}
async fn run() {
    let out = PathBuf::from(std::env::var("SEATA_SAME_GLOBAL_OUT").unwrap());
    let mode = std::env::var("SEATA_SAME_GLOBAL_MODE").unwrap();
    let shared = std::env::var("SEATA_SAME_GLOBAL_SHAPE").unwrap() == "shared";
    let endpoint = std::env::var("SEATA_SAME_GLOBAL_ENDPOINT")
        .unwrap()
        .parse()
        .unwrap();
    let mut admin = owned_mysql::admin().await;
    let source = MySqlDataSource::connect(
        owned_mysql::options(None)
            .with_java_tc_mysql_db_lock_profile()
            .require_at_jdbc_profile_binding(),
    )
    .await
    .unwrap();
    let manager = Arc::new(
        MySqlDataSourceManager::new(source.clone(), MySqlJdbcProfile::Connector8Default).unwrap(),
    );
    let identity = RegistrationIdentity::new(
        "1.1.0".into(),
        "same-global-rust".into(),
        "cross_lock".into(),
        None,
    )
    .unwrap();
    let tm = TransactionManager::builder(support::connection(endpoint), identity.clone())
        .request_timeout(Duration::from_secs(20))
        .build()
        .unwrap();
    let catalog = ResourceCatalog::new(2, 32767).unwrap();
    catalog.register(manager.clone()).unwrap();
    let journal = FileBranchStore::open(
        out.join("branches.log"),
        JournalOptions::new(16, 1048576, 65536, 8).unwrap(),
    )
    .await
    .unwrap();
    let rm = ResourceManager::builder(support::connection(endpoint), identity, catalog, journal)
        .request_timeout(Duration::from_secs(20))
        .callback_timeout(Duration::from_secs(20))
        .build()
        .unwrap();
    let config = TransactionConfig::builder("java-rust-same-global".into())
        .transaction_timeout(Duration::from_secs(180))
        .build()
        .unwrap();
    let mut global = tm.begin(&config).await.unwrap();
    let xid = global.xid().clone();
    let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let result = executor
        .exec(
            "UPDATE same_global_records SET v=? WHERE id=?",
            vec![rbs::Value::I32(11), rbs::Value::I32(1)],
        )
        .await
        .unwrap();
    assert_eq!(result.rows_affected, 1);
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
    let branch = receipt.identity().branch_id();
    let proof:(Vec<u8>,Vec<u8>,u8)=sqlx::query_as("SELECT u.rollback_info,b.undo_sha256,b.first_phase_committed FROM undo_log u JOIN seata_rs_at_branch_v1 b ON b.xid=CAST(u.xid AS BINARY) AND b.branch_id=u.branch_id WHERE u.xid=? AND u.branch_id=? AND u.log_status=0").bind(xid.as_str()).bind(branch).fetch_one(&mut admin).await.unwrap();
    assert_eq!(Sha256::digest(&proof.0).to_vec(), proof.1);
    assert_eq!(proof.2, 1);
    std::fs::write(out.join("rust.undo.json"), &proof.0).unwrap();
    save(
        &out,
        "rust-phase.json",
        serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"resource":manager.key().resource_id(),"pid":std::process::id(),"checksum":format!("{:x}",Sha256::digest(&proof.0)),"value":11}),
    );
    let http_port: u16 = std::env::var("SEATA_HTTP_BUSINESS_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let java = global.scope(|| async {
        assert_eq!(RootContext::current().unwrap().role(), GlobalTransactionRole::Launcher);
        let mut fields = vec![("TX_XID".to_owned(), b"stale-must-not-be-used".to_vec())];
        HttpXidPropagation::inject(&mut fields).unwrap();
        let mut request = format!("POST /participant HTTP/1.1\r\nHost: 127.0.0.1:{http_port}\r\nContent-Length: 0\r\nConnection: close\r\n");
        for (name, value) in fields { request.push_str(&format!("{}: {}\r\n", name, String::from_utf8(value).unwrap())); }
        request.push_str("\r\n"); std::fs::write(out.join("rust-http-request.http"), &request).unwrap();
        let mut socket = tokio::net::TcpStream::connect(("127.0.0.1", http_port)).await.unwrap();
        socket.write_all(request.as_bytes()).await.unwrap();
        let mut response = Vec::new();
        tokio::time::timeout(Duration::from_secs(90), socket.read_to_end(&mut response)).await.unwrap().unwrap();
        std::fs::write(out.join("rust-http-response.http"), &response).unwrap();
        if response.is_empty() {
            assert_eq!(mode, "response_lost"); None
        } else {
            assert_ne!(mode, "response_lost");
            let response = String::from_utf8(response).unwrap();
            assert!(response.starts_with(if mode == "java_failure" { "HTTP/1.1 409 Conflict\r\n" } else { "HTTP/1.1 200 OK\r\n" }), "{response}");
            let java: serde_json::Value = serde_json::from_str(response.split_once("\r\n\r\n").unwrap().1).unwrap();
            assert_eq!(java["xid"], xid.as_str()); assert_eq!(java["launcher"], false);
            assert_eq!(java["identity_source"], "original_http_interceptor");
            assert!(java["context_before"].is_null() && java["context_after"].is_null());
            if mode == "java_failure" {
                assert_eq!(java["outcome"], "local_rollback"); assert_eq!(java["mysql_error"], 1062); assert_eq!(java["normal_undo"], 0);
            } else {
                assert_eq!(java["outcome"], "committed"); assert_ne!(java["branch_id"].as_i64().unwrap(), branch);
            }
            Some(java)
        }
    }).await;
    assert!(RootContext::current().is_none());
    let commit = mode == "commit"
        && java
            .as_ref()
            .is_some_and(|value| value["outcome"] == "committed");
    save(
        &out,
        "http-observation.json",
        serde_json::json!({"xid":xid.as_str(), "pid":std::process::id(), "outcome":if java.is_some() {"received"} else {"unknown"}, "end_operation":if commit {"commit"} else {"rollback"}, "requests":1}),
    );
    let expected_held = if shared && mode != "java_failure" {
        31
    } else {
        11
    };
    assert_eq!(
        sqlx::query_scalar::<_, i32>("SELECT v FROM same_global_records WHERE id=1")
            .fetch_one(&mut admin)
            .await
            .unwrap(),
        expected_held
    );
    signal(&out, "end-release").await;
    if commit {
        global.commit().await.unwrap();
    } else {
        global.rollback().await.unwrap();
    }
    let deadline = Instant::now() + Duration::from_secs(50);
    while tm.get_status(&xid).await.unwrap().status() != GlobalStatus::Finished {
        assert!(Instant::now() < deadline);
        sleep(Duration::from_millis(50)).await;
    }
    let expected_final = if mode == "commit" { expected_held } else { 10 };
    assert_eq!(
        sqlx::query_scalar::<_, i32>("SELECT v FROM same_global_records WHERE id=1")
            .fetch_one(&mut admin)
            .await
            .unwrap(),
        expected_final
    );
    save(
        &out,
        "rust-finished.json",
        serde_json::json!({"xid":xid.as_str(),"branch_id":branch,"mode":mode,"value":expected_final,"pid":std::process::id()}),
    );
    signal(&out, "rust-stop").await;
    tm.shutdown().await.unwrap();
    rm.shutdown().await.unwrap();
    source.close().await.unwrap();
}
