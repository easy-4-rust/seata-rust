//! 实际 Linux/MySQL 的独立进程摘要恢复与原身份回调；对端为组件夹具。
#![cfg(feature = "experimental_changed_commit")]
#![allow(clippy::unwrap_used, clippy::expect_used)]
#[path = "support/callback_peer.rs"]
mod callback_peer;
#[path = "support/first_phase_fixture.rs"]
#[allow(dead_code)]
mod first_fixture;
#[path = "support/undo_store_fixture.rs"]
#[allow(dead_code)]
mod fixture;
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
#[path = "support/rm_recovery_fixture.rs"]
#[allow(dead_code)]
mod recovery;
#[path = "../../seata_rm/tests/support/rm_peer.rs"]
mod rm_fixture;

use seata_at::{JacksonUndoLogParser, MySqlJdbcProfile};
use seata_db_mysql::{
    DbError, MySqlCommitRecoveryError, MySqlCommitRecoveryOutcome, MySqlDataSource,
    MySqlDataSourceManager,
};
use seata_protocol::{BranchStatus, ResultCode};
use seata_rm::{BranchPhase, BranchResource};
use sha2::{Digest, Sha256};
use std::time::Duration;

const XID: &str = "linux-checksum:original";

/// 独立 OS 进程只读取原提交尝试，禁止登记或重放业务。
#[tokio::test]
#[ignore = "only launched by the owned checksum parent"]
async fn checksum_recovery_process() {
    let mode = std::env::var("SEATA_CHECKSUM_CHILD").unwrap();
    let ds = MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let adapter =
        MySqlDataSourceManager::new(ds.clone(), MySqlJdbcProfile::Connector8Default).unwrap();
    let attempt = adapter.load_commit_attempt(XID, 42).await.unwrap().unwrap();
    assert_eq!(attempt.identity().xid(), XID);
    assert_eq!(
        attempt.identity().application_data(),
        Some("prepare-fixture-app")
    );
    let result = adapter.recover_commit_attempt(XID, 42).await;
    if mode == "modified" {
        assert!(matches!(
            result,
            Err(MySqlCommitRecoveryError::Observation {
                source: DbError::UndoChecksumMismatch
            })
        ));
    } else {
        assert_eq!(mode, "restored");
        assert_eq!(result.unwrap(), MySqlCommitRecoveryOutcome::Applied);
    }
    fixture::save(
        &format!("child-{mode}.json"),
        &serde_json::json!({
            "pid":std::process::id(),"mode":mode,"xid":XID,"branch_id":42,
            "resource_id":attempt.identity().resource().resource_id(),
            "result":if mode=="modified" {"UndoChecksumMismatch"} else {"Applied"}
        }),
    );
    ds.close().await.unwrap();
}

async fn child(mode: &'static str) {
    let result = tokio::task::spawn_blocking(move || {
        let mut process = std::process::Command::new(std::env::current_exe().unwrap());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            process.creation_flags(0x08000000);
        }
        let mut child = process
            .args([
                "--exact",
                "checksum_recovery_process",
                "--ignored",
                "--nocapture",
            ])
            .env("SEATA_CHECKSUM_CHILD", mode)
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::piped())
            .spawn()
            .unwrap();
        let pid = child.id();
        assert_ne!(pid, std::process::id());
        let deadline = std::time::Instant::now() + Duration::from_secs(20);
        while child.try_wait().unwrap().is_none() {
            if std::time::Instant::now() >= deadline {
                child.kill().unwrap();
                let _ = child.wait();
                panic!("owned recovery child timed out");
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let result = child.wait_with_output().unwrap();
        assert!(
            result.status.success(),
            "{}",
            String::from_utf8_lossy(&result.stderr)
        );
        (pid, String::from_utf8(result.stdout).unwrap())
    })
    .await
    .unwrap();
    fixture::save(
        &format!("child-{mode}-exit.json"),
        &serde_json::json!({
            "pid":result.0,"exit_code":0,"stdout":result.1
        }),
    );
}

#[tokio::test]
#[ignore = "requires owned real MySQL and isolated process runtime"]
async fn persisted_checksum_rejects_modified_undo_then_same_branch_completes() {
    let mut h = first_fixture::Harness::start(Duration::from_secs(5), Duration::from_secs(2)).await;
    for migration in [
        include_str!("../migrations/003_seata_rs_at_commit_decision.sql"),
        include_str!("../migrations/004_seata_rs_at_first_phase_witness.sql"),
        include_str!("../migrations/006_seata_rs_at_commit_attempt.sql"),
        include_str!("../migrations/007_seata_rs_at_commit_report_started.sql"),
        include_str!("../migrations/013_seata_rs_at_undo_checksum.sql"),
    ] {
        sqlx::raw_sql(migration)
            .execute(&mut h.admin)
            .await
            .unwrap();
    }
    let transaction = h.transaction().await;
    let client = h.rm.client();
    let server = async {
        let mut socket = h.accept().await;
        let id = first_fixture::request(&mut socket, XID).await;
        first_fixture::positive(&mut socket, id).await;
        socket
    };
    let (prepared, mut socket) = tokio::join!(
        h.adapter.prepare_transaction(
            transaction,
            &client,
            XID,
            Some("prepare-fixture-app".into())
        ),
        server
    );
    let receipt = prepared
        .unwrap()
        .lock_commit_preconditions()
        .await
        .unwrap()
        .commit_changed(&h.adapter)
        .await
        .unwrap();
    assert_eq!(receipt.identity().branch_id(), 42);
    let original: Vec<u8> =
        sqlx::query_scalar("SELECT rollback_info FROM undo_log WHERE xid=? AND branch_id=42")
            .bind(XID)
            .fetch_one(&mut h.admin)
            .await
            .unwrap();
    let witness: (u16, u8, Vec<u8>) = sqlx::query_as("SELECT schema_version,first_phase_committed,undo_sha256 FROM seata_rs_at_branch_v1 WHERE xid=? AND branch_id=42")
        .bind(XID.as_bytes()).fetch_one(&mut h.admin).await.unwrap();
    assert_eq!((witness.0, witness.1), (4, 1));
    assert_eq!(witness.2, Sha256::digest(&original).as_slice());
    let modified = String::from_utf8(original.clone())
        .unwrap()
        .replace("prepared_fixture", "tampered_fixture")
        .into_bytes();
    assert_eq!(original.len(), modified.len());
    assert_ne!(original, modified);
    assert!(JacksonUndoLogParser::default()
        .decode(&modified)
        .unwrap()
        .is_some());
    sqlx::query("UPDATE undo_log SET rollback_info=? WHERE xid=? AND branch_id=42")
        .bind(&modified)
        .bind(XID)
        .execute(&mut h.admin)
        .await
        .unwrap();
    child("modified").await;
    assert_eq!(
        callback_peer::callback(
            &mut socket,
            h.adapter.key(),
            XID,
            42,
            -710,
            Some("prepare-fixture-app"),
            BranchPhase::Rollback
        )
        .await,
        (
            ResultCode::Success,
            BranchStatus::PhaseTwoRollbackFailedRetryable
        )
    );
    assert_eq!(fixture::count(&mut h.admin, "undo_work").await, 1);
    assert_eq!(fixture::count(&mut h.admin, "undo_log").await, 1);
    let terminal: u8 = sqlx::query_scalar("SELECT terminal FROM seata_rs_at_branch_v1")
        .fetch_one(&mut h.admin)
        .await
        .unwrap();
    assert_eq!(terminal, 0);
    let retained: Vec<u8> = sqlx::query_scalar("SELECT undo_sha256 FROM seata_rs_at_branch_v1")
        .fetch_one(&mut h.admin)
        .await
        .unwrap();
    assert_eq!(retained, witness.2);
    sqlx::query("UPDATE undo_log SET rollback_info=? WHERE xid=? AND branch_id=42")
        .bind(&original)
        .bind(XID)
        .execute(&mut h.admin)
        .await
        .unwrap();
    child("restored").await;
    assert_eq!(
        callback_peer::callback(
            &mut socket,
            h.adapter.key(),
            XID,
            42,
            -711,
            Some("prepare-fixture-app"),
            BranchPhase::Rollback
        )
        .await,
        (ResultCode::Success, BranchStatus::PhaseTwoRollbacked)
    );
    // 恢复仲裁保留同身份 Guard；完成后不得将其误报为未清理的 Normal Undo。
    let guard: (i64, String, i32, Vec<u8>) =
        sqlx::query_as("SELECT branch_id,xid,log_status,rollback_info FROM undo_log")
            .fetch_one(&mut h.admin)
            .await
            .unwrap();
    assert_eq!(guard, (42, XID.into(), 1, b"{}".to_vec()));
    fixture::save(
        "checksum-observation.json",
        &serde_json::json!({
            "parent_pid":std::process::id(),"xid":XID,"branch_id":42,
            "original_bytes":original,"modified_bytes":modified,"stored_sha256":witness.2,
            "modified_callback":"PhaseTwoRollbackFailedRetryable","restored_callback":"PhaseTwoRollbacked",
            "retained_guard":{"branch_id":guard.0,"xid":guard.1,"log_status":guard.2,"rollback_info":guard.3}
        }),
    );
    assert_eq!(h.closed_counts(&mut socket).await, (0, 1, (1, 2, 1)));
}
