//! 正常 TCC 接管现场的原日志副本，使用正式存储核对身份和持久状态。
//! 对应 Java: 无直接对象；Rust 持久日志跨进程重开验收。
#![cfg(feature = "tcc")]
#![allow(clippy::unwrap_used)]
use seata_protocol::BranchType;
use seata_rm::{BranchIdentity, BranchPhase, BranchRecordState, FileBranchStore, JournalOptions};
use seata_transport::ResourceKey;
use serde_json::{json, Value};
use std::{collections::HashSet, path::Path};

fn expected_state(value: &str) -> Option<BranchRecordState> {
    match value {
        "Pending" => Some(BranchRecordState::Pending),
        "Completed" => Some(BranchRecordState::Completed),
        _ => None,
    }
}

fn owned_directory(path: &Path) -> bool {
    path.is_absolute()
        && if cfg!(windows) {
            path.starts_with("D:/codex-builds") || path.starts_with("E:/codex-builds")
        } else {
            path.starts_with("/seata-owned-runtime")
        }
}

#[tokio::test]
#[ignore = "requires immutable original TCC journal and identity ledger from owned controller"]
async fn formal_store_reopens_original_tcc_identities_without_writes() {
    let folder = std::path::PathBuf::from(std::env::var_os("SEATA_TCC_REPLAY_OUT").unwrap());
    assert!(owned_directory(&folder));
    let state_name = std::env::var("SEATA_TCC_REPLAY_STATE").unwrap();
    let expected = expected_state(&state_name).unwrap();
    let phase_name = std::env::var("SEATA_TCC_REPLAY_PHASE").unwrap();
    let phase = match phase_name.as_str() {
        "Commit" => BranchPhase::Commit,
        "Rollback" => BranchPhase::Rollback,
        _ => panic!("original callback direction required"),
    };
    let path = folder.join("journal.bin");
    let before = std::fs::read(&path).unwrap();
    let identities: Vec<Value> =
        serde_json::from_slice(&std::fs::read(folder.join("identities.json")).unwrap()).unwrap();
    assert!(!identities.is_empty() && identities.len() <= 2);
    let store = FileBranchStore::open(
        path.clone(),
        JournalOptions::new(16, 1048576, 65536, 16).unwrap(),
    )
    .await
    .unwrap();
    let mut keys = HashSet::new();
    for row in &identities {
        let xid = row["xid"].as_str().unwrap().to_owned();
        let branch_id = row["branch_id"].as_i64().unwrap();
        assert!(keys.insert((xid.clone(), branch_id)));
        let identity = BranchIdentity::new(
            xid,
            branch_id,
            ResourceKey::new(BranchType::Tcc, row["resource"].as_str().unwrap().into()).unwrap(),
            Some(row["application_data"].as_str().unwrap().into()),
        )
        .unwrap();
        let lease = store.lease(identity, phase).await.unwrap();
        assert_eq!(lease.state(), Some(expected));
    }
    let metrics = store.metrics_sampler().snapshot(phase);
    let count = u64::try_from(identities.len()).unwrap();
    assert_eq!(
        (metrics.journal_pending, metrics.journal_completed),
        if expected == BranchRecordState::Pending {
            (count, 0)
        } else {
            (0, count)
        }
    );
    drop(store);
    assert_eq!(std::fs::read(path).unwrap(), before);
    std::fs::write(
        folder.join("reopened.json"),
        serde_json::to_vec_pretty(&json!({"pid":std::process::id(),"state":state_name,
            "phase":phase_name,"branches":count,"journal_pending":metrics.journal_pending,
            "journal_completed":metrics.journal_completed,"bytes_unchanged":true}))
        .unwrap(),
    )
    .unwrap();
}

#[test]
fn only_explicit_durable_states_are_admitted() {
    assert_eq!(expected_state("Pending"), Some(BranchRecordState::Pending));
    assert_eq!(
        expected_state("Completed"),
        Some(BranchRecordState::Completed)
    );
    assert_eq!(expected_state("Finished"), None);
    assert_eq!(expected_state("Processing"), None);
}

#[test]
fn replay_directory_stays_in_owned_roots() {
    if cfg!(windows) {
        assert!(owned_directory(Path::new("D:/codex-builds/tcc-replay")));
        assert!(owned_directory(Path::new("E:/codex-builds/tcc-replay")));
        assert!(!owned_directory(Path::new("C:/tcc-replay")));
        assert!(!owned_directory(Path::new("F:/tcc-replay")));
    } else {
        assert!(owned_directory(Path::new("/seata-owned-runtime/replay")));
        assert!(!owned_directory(Path::new("/tmp/replay")));
    }
    assert!(!owned_directory(Path::new("relative")));
}
