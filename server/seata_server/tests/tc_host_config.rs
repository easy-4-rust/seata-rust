//! 进程配置的静态拒绝边界。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
use seata_server::TcHost;
#[test]
fn host_never_accepts_a_missing_configuration() {
    assert!(TcHost::load(std::path::Path::new(
        "D:/Temp/seata-deliberately-missing-config.json"
    ))
    .is_err());
}

#[path = "support/host_fixture.rs"]
mod fixture;
#[test]
fn shared_tm_authorization_is_explicit_and_only_extends_an_rm_credential() {
    let mut fixture = fixture::Fixture::new(3306, "127.0.0.1:8091".parse().unwrap());
    fixture.value["credentials"][1]["allow_tm"] = serde_json::json!(true);
    assert!(TcHost::load(&fixture.config()).is_ok());
    fixture.value["credentials"][0]["allow_tm"] = serde_json::json!(true);
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value["credentials"][0]["allow_tm"] = serde_json::json!(false);
    assert!(TcHost::load(&fixture.config()).is_ok());
    fixture.value["credentials"][1]["allow_tm"] = serde_json::json!(null);
    assert!(TcHost::load(&fixture.config()).is_err());
}
#[test]
fn fixture_directories_remain_independent_with_identical_clock_samples() {
    let barrier = std::sync::Arc::new(std::sync::Barrier::new(8));
    let tasks: Vec<_> = (0..8)
        .map(|_| {
            let barrier = barrier.clone();
            std::thread::spawn(move || {
                barrier.wait();
                fixture::Fixture::with_timestamp(3306, "127.0.0.1:8091".parse().unwrap(), 1)
            })
        })
        .collect();
    let fixtures: Vec<_> = tasks.into_iter().map(|task| task.join().unwrap()).collect();
    let directories: std::collections::HashSet<_> = fixtures
        .iter()
        .map(|fixture| fixture.directory.clone())
        .collect();
    assert_eq!(directories.len(), 8);
    assert!(directories.iter().all(|directory| directory.is_dir()));
}
#[test]
fn host_configuration_is_strict_bounded_and_redacted() {
    let mut fixture = fixture::Fixture::new(3306, "127.0.0.1:8091".parse().unwrap());
    let original = fixture.value.clone();
    let host = TcHost::load(&fixture.config()).unwrap();
    assert_eq!(format!("{host:?}"), "TcHost { .. }");
    for (pointer, value) in [
        ("/schema_version", serde_json::json!(2)),
        ("/mysql/host", serde_json::json!("remote.example.test")),
        ("/budgets/database_connections", serde_json::json!(1)),
        ("/retry/concurrent", serde_json::json!(64)),
        ("/credentials/0/role", serde_json::json!("admin")),
        ("/listen", serde_json::json!("0.0.0.0:8091")),
        (
            "/tls/private_key_der_file",
            serde_json::json!("missing-secret-key"),
        ),
    ] {
        fixture.value = original.clone();
        *fixture.value.pointer_mut(pointer).unwrap() = value;
        assert!(TcHost::load(&fixture.config()).is_err(), "{pointer}");
    }
    fixture.value = original.clone();
    fixture.value["unexpected"] = serde_json::json!(true);
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value = original.clone();
    fixture.value["mysql"]["unexpected"] = serde_json::json!(true);
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value = original;
    let path = fixture.config();
    std::fs::write(&path, vec![b' '; 262145]).unwrap();
    assert!(TcHost::load(&path).is_err());
}

#[test]
fn host_rejects_an_excessive_aggregate_frame_queue_budget() {
    let mut fixture = fixture::Fixture::new(3306, "127.0.0.1:8091".parse().unwrap());
    fixture.value["budgets"]["maximum_connections"] = serde_json::json!(256);
    fixture.value["budgets"]["maximum_pending"] = serde_json::json!(1024);
    fixture.value["budgets"]["maximum_frame_bytes"] = serde_json::json!(1048576);
    assert!(TcHost::load(&fixture.config()).is_err());
}

#[test]
fn certificate_mode_is_explicit_exclusive_and_bounded() {
    use sha2::{Digest, Sha256};
    let mut fixture = fixture::Fixture::new(3306, "127.0.0.1:8091".parse().unwrap());
    fixture.value["credentials"][0]
        .as_object_mut()
        .unwrap()
        .remove("secret_file");
    fixture.value["credentials"][0]["auth_mode"] = serde_json::json!("peer_certificate");
    fixture.value["credentials"][0]["peer_certificate_sha256"] = serde_json::json!(format!(
        "{:x}",
        Sha256::digest(&fixture.pki.client_certificate)
    ));
    assert!(TcHost::load(&fixture.config()).is_ok());
    let valid = fixture.value.clone();
    fixture.value["credentials"][0]["secret_file"] = serde_json::json!("tm.secret");
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value = valid.clone();
    fixture.value["credentials"][0]["auth_mode"] = serde_json::json!("shared_secret");
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value = valid.clone();
    fixture.value["credentials"][0]["peer_certificate_sha256"] = serde_json::json!("00".repeat(32));
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value = valid.clone();
    fixture.value["credentials"][0]["peer_certificate_sha256"] = serde_json::json!("xx".repeat(32));
    assert!(TcHost::load(&fixture.config()).is_err());
    fixture.value = valid;
    fixture.value["credentials"][0]
        .as_object_mut()
        .unwrap()
        .remove("auth_mode");
    assert!(TcHost::load(&fixture.config()).is_err());
}
