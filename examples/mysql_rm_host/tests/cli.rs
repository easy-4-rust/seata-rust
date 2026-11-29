//! 使用真实二进制验证命令、流、错误分类及静态拒绝边界。
#![allow(clippy::unwrap_used)]
use std::{
    fs,
    path::PathBuf,
    process::{Command, Output, Stdio},
    sync::atomic::{AtomicU64, Ordering},
    time::{Duration, Instant},
};

fn run(args: &[&std::ffi::OsStr]) -> Output {
    let mut child = Command::new(env!("CARGO_BIN_EXE_seata-mysql-rm-host"))
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .env_remove("SEATA_HOST_TEST_PASSWORD")
        .env_remove("SEATA_HOST_TEST_TOKEN")
        .spawn()
        .unwrap();
    let deadline = Instant::now() + Duration::from_secs(10);
    while child.try_wait().unwrap().is_none() {
        if Instant::now() >= deadline {
            child.kill().unwrap();
            panic!("owned CLI process exceeded deadline");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    child.wait_with_output().unwrap()
}
fn directory() -> PathBuf {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let base = PathBuf::from(format!(
        "D:/codex-builds/mysql rm host cli {} {}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir_all(&base).unwrap();
    base
}
fn documents() -> (PathBuf, PathBuf) {
    let base = directory();
    let client = base.join("client 配置.json");
    let host = base.join("host 配置.json");
    fs::write(
        &client,
        include_bytes!("../../../crates/seata_client/tests/data/client_config.json"),
    )
    .unwrap();
    fs::write(&host,serde_json::to_vec(&serde_json::json!({"schema_version":1,
        "database":{"host":"127.0.0.1","port":9,"user":"root","password_env":"SEATA_HOST_TEST_PASSWORD","database":"seata_host","jdbc_profile":1,
            "maximum_connections":2,"acquire_timeout_ms":100,"operation_timeout_ms":100,"no_auto_value_on_zero":false,"tls":{"mode":"insecure_loopback"}},
        "journal":{"path":base.join("branches.log"),"max_branches":16,"max_file_bytes":1048576,"max_record_bytes":65536,"max_leases":16},
        "metrics":{"address":"127.0.0.1:0","token_env":"SEATA_HOST_TEST_TOKEN"}})).unwrap()).unwrap();
    (client, host)
}
fn config_error(client: &std::path::Path, host: &std::path::Path) -> serde_json::Value {
    let out = run(&[
        "--client-config".as_ref(),
        client.as_os_str(),
        "--host-config".as_ref(),
        host.as_os_str(),
    ]);
    assert_eq!(out.status.code(), Some(78));
    assert!(out.stdout.is_empty());
    let error: serde_json::Value = serde_json::from_slice(&out.stderr).unwrap();
    assert_eq!(error["schema_version"], 1);
    assert_eq!(error["event"], "error");
    error
}

#[test]
fn help_version_and_usage_are_real_process_protocols() {
    for flag in ["--help", "--version"] {
        let out = run(&[flag.as_ref()]);
        assert!(out.status.success());
        assert!(out.stderr.is_empty());
        assert!(String::from_utf8(out.stdout)
            .unwrap()
            .contains("seata-mysql-rm-host"));
    }
    for args in [
        vec![],
        vec!["--unknown"],
        vec!["--client-config"],
        vec!["--help", "--version"],
        vec![
            "--client-config",
            "relative.json",
            "--host-config",
            "relative.json",
        ],
        vec!["--stdin-shutdown", "--stdin-shutdown"],
    ] {
        let args: Vec<_> = args.iter().map(std::ffi::OsStr::new).collect();
        let out = run(&args);
        assert_eq!(out.status.code(), Some(64));
        assert!(out.stdout.is_empty());
        let value: serde_json::Value = serde_json::from_slice(&out.stderr).unwrap();
        assert_eq!(value["stage"], "usage");
    }
}

#[test]
fn strict_documents_and_missing_secrets_are_rejected_without_echoing() {
    let (client, host) = documents();
    let error = config_error(&client, &host);
    assert_eq!(error["stage"], "environment");
    let original = fs::read(&host).unwrap();
    let mut value: serde_json::Value = serde_json::from_slice(&original).unwrap();
    value["password"] = "SENSITIVE-INLINE-SENTINEL".into();
    fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
    let error = config_error(&client, &host);
    assert_eq!(error["stage"], "host_document");
    assert!(!error.to_string().contains("SENSITIVE"));
    fs::write(&host, b"{\"schema_version\":1,\"schema_version\":1}").unwrap();
    assert_eq!(config_error(&client, &host)["stage"], "host_document");
    fs::write(&host, vec![b' '; 65537]).unwrap();
    assert_eq!(config_error(&client, &host)["stage"], "configuration_file");
    assert!(!host.parent().unwrap().join("branches.log").exists());
}

#[test]
fn permission_manifest_is_accepted_before_secret_validation() {
    let (client, host) = documents();
    let mut value: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    value["at_permissions"] =
        serde_json::json!({"business_tables":["orders","order_items"],"check_timeout_ms":2000});
    fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
    let error = config_error(&client, &host);
    assert_eq!(error["stage"], "environment");
}

#[test]
fn invalid_permission_manifests_fail_before_secrets_or_network() {
    let (client, host) = documents();
    let original: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    for settings in [
        serde_json::json!({"business_tables":[],"check_timeout_ms":2000}),
        serde_json::json!({"business_tables":["orders","ORDERS"],"check_timeout_ms":2000}),
        serde_json::json!({"business_tables":["undo_log"],"check_timeout_ms":2000}),
        serde_json::json!({"business_tables":["seata_rs_at_branch_v1"],"check_timeout_ms":2000}),
        serde_json::json!({"business_tables":["other.orders"],"check_timeout_ms":2000}),
        serde_json::json!({"business_tables":["orders"],"check_timeout_ms":99}),
        serde_json::json!({"business_tables":["orders"],"check_timeout_ms":30001}),
    ] {
        let mut value = original.clone();
        value["at_permissions"] = settings;
        fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
        assert_eq!(config_error(&client, &host)["stage"], "at_permissions");
    }
}

#[test]
fn tm_only_and_conflicting_tls_are_rejected_before_assets() {
    let (client, host) = documents();
    let original = fs::read(&client).unwrap();
    let mut value: serde_json::Value = serde_json::from_slice(&original).unwrap();
    value["roles"] = "tm".into();
    fs::write(&client, serde_json::to_vec(&value).unwrap()).unwrap();
    assert_eq!(config_error(&client, &host)["stage"], "rm_role_required");
    fs::write(&client, original).unwrap();
    let mut value: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    value["tc_tls"] = serde_json::json!({"server_name":"localhost","roots_der":["E:/not-read-root.der"],"certificate_chain_der":["E:/not-read-client.der"],"private_key_der":"E:/not-read-key.der"});
    fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
    assert_eq!(config_error(&client, &host)["stage"], "tc_tls_policy");
}
