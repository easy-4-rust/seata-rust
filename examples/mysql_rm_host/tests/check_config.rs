//! 部署前检查必须通过真实进程证明不触碰远端服务或持久日志。
#![allow(clippy::unwrap_used)]
use std::{
    fs,
    net::TcpListener,
    path::{Path, PathBuf},
    process::{Command, Output, Stdio},
    sync::atomic::{AtomicU64, Ordering},
    time::{Duration, Instant},
};

fn documents() -> (PathBuf, PathBuf, Vec<TcpListener>) {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    #[cfg(windows)]
    let root = PathBuf::from("E:/codex-builds");
    #[cfg(not(windows))]
    let root = PathBuf::from(
        std::env::var_os("SEATA_PREFLIGHT_TEST_ROOT")
            .unwrap_or_else(|| panic!("controller must supply its exclusive mounted test root")),
    );
    assert!(root.is_absolute());
    let base = root.join(format!(
        "host preflight {} {}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir_all(&base).unwrap();
    let listeners: Vec<_> = (0..3)
        .map(|_| {
            let listener = TcpListener::bind("127.0.0.1:0").unwrap();
            listener.set_nonblocking(true).unwrap();
            listener
        })
        .collect();
    let client = base.join("client 配置.json");
    let host = base.join("host 配置.json");
    let mut value: serde_json::Value = serde_json::from_slice(include_bytes!(
        "../../../crates/seata_client/tests/data/client_config.json"
    ))
    .unwrap();
    value["network"]["endpoint"] = listeners[1].local_addr().unwrap().to_string().into();
    fs::write(&client, serde_json::to_vec(&value).unwrap()).unwrap();
    let config = serde_json::json!({"schema_version":1,
        "database":{"host":"127.0.0.1","port":listeners[0].local_addr().unwrap().port(),
            "user":"preflight-private-user","password_env":"SEATA_PREFLIGHT_PASSWORD","database":"seata_host","jdbc_profile":1,
            "maximum_connections":2,"acquire_timeout_ms":100,"operation_timeout_ms":100,"no_auto_value_on_zero":false,"tls":{"mode":"insecure_loopback"}},
        "journal":{"path":base.join("branches.log"),"max_branches":16,"max_file_bytes":1048576,"max_record_bytes":65536,"max_leases":16},
        "metrics":{"address":listeners[2].local_addr().unwrap().to_string(),"token_env":"SEATA_PREFLIGHT_TOKEN"},
        "structured_logs":{"path":base.join("events.jsonl"),"capacity":16,"maximum_record_bytes":8192,
            "maximum_file_bytes":1048576,"records_per_sync":1,"sync_interval_ms":10,"shutdown_timeout_ms":1000,"rotation_files":2}});
    fs::write(&host, serde_json::to_vec(&config).unwrap()).unwrap();
    fs::write(
        base.join("branches.log"),
        b"opaque existing journal must not be read or repaired\n",
    )
    .unwrap();
    (client, host, listeners)
}
fn execute(client: &Path, host: &Path, flags: &[&str], secrets: bool) -> Output {
    #[cfg(windows)]
    let binary = PathBuf::from(env!("CARGO_BIN_EXE_seata-mysql-rm-host"));
    #[cfg(not(windows))]
    let binary = PathBuf::from(std::env::var_os("SEATA_PREFLIGHT_HOST").unwrap_or_else(|| {
        panic!("cross-built controller must supply the actual mounted host ELF")
    }));
    assert!(binary.is_absolute());
    let mut cmd = Command::new(binary);
    cmd.args(flags)
        .arg("--client-config")
        .arg(client)
        .arg("--host-config")
        .arg(host)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .env_remove("SEATA_PREFLIGHT_PASSWORD")
        .env_remove("SEATA_PREFLIGHT_TOKEN");
    if secrets {
        cmd.env("SEATA_PREFLIGHT_PASSWORD", "preflight-private-password")
            .env(
                "SEATA_PREFLIGHT_TOKEN",
                "preflight-private-token-12345678901234567890",
            );
    }
    let mut child = cmd.spawn().unwrap();
    let deadline = Instant::now() + Duration::from_secs(10);
    while child.try_wait().unwrap().is_none() {
        if Instant::now() >= deadline {
            child.kill().unwrap();
            let _ = child.wait();
            panic!("owned preflight child exceeded deadline");
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    child.wait_with_output().unwrap()
}
fn snapshot(base: &Path) -> Vec<(PathBuf, Vec<u8>)> {
    let mut entries: Vec<_> = fs::read_dir(base)
        .unwrap()
        .map(|entry| {
            let path = entry.unwrap().path();
            let bytes = fs::read(&path).unwrap();
            (path, bytes)
        })
        .collect();
    entries.sort();
    entries
}
fn no_connections(listeners: &[TcpListener]) {
    for listener in listeners {
        assert_eq!(
            listener.accept().unwrap_err().kind(),
            std::io::ErrorKind::WouldBlock
        );
    }
}
#[test]
fn xa_mode_is_explicit_and_feature_gated_without_static_side_effects() {
    let (client, host, listeners) = documents();
    let mut value: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    value["transaction_mode"] = "xa".into();
    value["database"]["jdbc_profile"] = serde_json::Value::Null;
    fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
    let before = snapshot(host.parent().unwrap());
    let output = execute(&client, &host, &["--check-config"], true);
    if cfg!(feature = "xa") {
        assert_eq!(
            output.status.code(),
            Some(0),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
        assert!(output.stderr.is_empty());
    } else {
        assert_eq!(output.status.code(), Some(78));
        let error: serde_json::Value = serde_json::from_slice(&output.stderr).unwrap();
        assert_eq!(error["stage"], "transaction_mode");
        assert!(output.stdout.is_empty());
    }
    assert_eq!(snapshot(host.parent().unwrap()), before);
    no_connections(&listeners);
}

#[test]
fn unknown_mode_and_xa_at_configuration_are_refused_before_network() {
    let (client, host, listeners) = documents();
    let original: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    for (mode, permission, profile) in [
        ("tcc", false, false),
        ("XA", false, false),
        ("xa", false, true),
        ("xa", true, false),
    ] {
        let mut value = original.clone();
        value["transaction_mode"] = mode.into();
        if !profile {
            value["database"]["jdbc_profile"] = serde_json::Value::Null;
        }
        if permission {
            value["at_permissions"] =
                serde_json::json!({"business_tables":["accounts"],"check_timeout_ms":1000});
        }
        fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
        let before = snapshot(host.parent().unwrap());
        let output = execute(&client, &host, &["--check-config"], true);
        assert_eq!(output.status.code(), Some(78));
        assert!(output.stdout.is_empty());
        assert_eq!(snapshot(host.parent().unwrap()), before);
        no_connections(&listeners);
    }
}

#[cfg(feature = "xa")]
#[test]
fn xa_requires_two_pool_slots_before_network() {
    let (client, host, listeners) = documents();
    let mut value: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    value["transaction_mode"] = "xa".into();
    value["database"]["jdbc_profile"] = serde_json::Value::Null;
    value["database"]["maximum_connections"] = 1.into();
    fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
    let before = snapshot(host.parent().unwrap());
    let output = execute(&client, &host, &["--check-config"], true);
    assert_eq!(output.status.code(), Some(78));
    let error: serde_json::Value = serde_json::from_slice(&output.stderr).unwrap();
    assert_eq!(error["stage"], "database_configuration");
    assert_eq!(snapshot(host.parent().unwrap()), before);
    no_connections(&listeners);
}
#[test]
fn check_config_reports_static_success_without_network_or_file_mutation() {
    let (client, host, listeners) = documents();
    let base = host.parent().unwrap();
    let before = snapshot(base);
    let out = execute(&client, &host, &["--check-config"], true);
    assert_eq!(
        out.status.code(),
        Some(0),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(out.stderr.is_empty());
    assert_eq!(
        out.stdout,
        b"{\"schema_version\":1,\"event\":\"configuration_validated\",\"static_only\":true}\n"
    );
    assert_eq!(snapshot(base), before);
    no_connections(&listeners);
}
#[test]
fn check_config_rejects_configuration_without_success_or_side_effects() {
    let (client, host, listeners) = documents();
    let base = host.parent().unwrap();
    let original: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    for (stage, secrets, change) in [
        ("environment", false, serde_json::json!({})),
        ("host_schema", true, serde_json::json!({"schema_version":2})),
        (
            "host_document",
            true,
            serde_json::json!({"password":"private-inline-sentinel"}),
        ),
        ("database_tls_identity", true, {
            let mut database = original["database"].clone();
            database["tls"] = serde_json::json!({"mode":"verify_identity", "client_certificate_pem":base.join("missing-private-cert.pem")});
            serde_json::json!({"database":database})
        }),
        ("configuration_file", true, {
            let mut database = original["database"].clone();
            database["tls"] = serde_json::json!({"mode":"verify_identity", "ca_pem":base.join("missing-private-ca.pem")});
            serde_json::json!({"database":database})
        }),
        ("structured_logging", true, {
            let mut logging = original["structured_logs"].clone();
            logging["capacity"] = 0.into();
            serde_json::json!({"structured_logs":logging})
        }),
    ] {
        let mut value = original.clone();
        for (key, value_change) in change.as_object().unwrap() {
            value[key] = value_change.clone();
        }
        fs::write(&host, serde_json::to_vec(&value).unwrap()).unwrap();
        let before = snapshot(base);
        let out = execute(&client, &host, &["--check-config"], secrets);
        assert_eq!(out.status.code(), Some(78));
        assert!(out.stdout.is_empty());
        let error: serde_json::Value = serde_json::from_slice(&out.stderr).unwrap();
        assert_eq!(error["stage"], stage);
        assert!(!String::from_utf8_lossy(&out.stderr).contains("private"));
        assert_eq!(snapshot(base), before);
        no_connections(&listeners);
    }
}
#[test]
fn check_config_conflicting_and_duplicate_flags_are_usage_errors() {
    let (client, host, listeners) = documents();
    for flags in [
        vec!["--check-config", "--check-config"],
        vec!["--check-config", "--stdin-shutdown"],
        vec!["--stdin-shutdown", "--check-config"],
    ] {
        let before = snapshot(host.parent().unwrap());
        let out = execute(&client, &host, &flags, true);
        assert_eq!(out.status.code(), Some(64));
        assert!(out.stdout.is_empty());
        assert_eq!(
            serde_json::from_slice::<serde_json::Value>(&out.stderr).unwrap()["stage"],
            "usage"
        );
        assert_eq!(snapshot(host.parent().unwrap()), before);
        no_connections(&listeners);
    }
}

#[test]
fn check_config_parses_tc_identity_instead_of_only_checking_paths() {
    let (client, host, listeners) = documents();
    let base = host.parent().unwrap();
    let material = base.join("private-invalid.der");
    fs::write(&material, b"not a DER certificate or key").unwrap();
    let mut client_value: serde_json::Value =
        serde_json::from_slice(&fs::read(&client).unwrap()).unwrap();
    client_value["transport"] = "mutual_tls".into();
    fs::write(&client, serde_json::to_vec(&client_value).unwrap()).unwrap();
    let mut host_value: serde_json::Value =
        serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    host_value["tc_tls"] = serde_json::json!({"server_name":"localhost", "roots_der":[material],
        "certificate_chain_der":[material], "private_key_der":material});
    fs::write(&host, serde_json::to_vec(&host_value).unwrap()).unwrap();
    let before = snapshot(base);
    let out = execute(&client, &host, &["--check-config"], true);
    assert_eq!(out.status.code(), Some(78));
    assert!(out.stdout.is_empty());
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&out.stderr).unwrap()["stage"],
        "tc_tls_material"
    );
    assert!(!String::from_utf8_lossy(&out.stderr).contains("private"));
    assert_eq!(snapshot(base), before);
    no_connections(&listeners);
}

#[test]
fn xa_access_settings_are_mode_bound_and_budgeted_without_io() {
    let (client, host, listeners) = documents();
    let base = host.parent().unwrap();
    let original: serde_json::Value = serde_json::from_slice(&fs::read(&host).unwrap()).unwrap();
    for timeout in [0, 99, 30_001] {
        let mut config = original.clone();
        config["transaction_mode"] = "xa".into();
        config["database"]
            .as_object_mut()
            .unwrap()
            .remove("jdbc_profile");
        config["xa_permissions"] = serde_json::json!({"check_timeout_ms":timeout});
        fs::write(&host, serde_json::to_vec(&config).unwrap()).unwrap();
        let before = snapshot(base);
        let out = execute(&client, &host, &["--check-config"], true);
        assert_eq!(out.status.code(), Some(78));
        let stage =
            serde_json::from_slice::<serde_json::Value>(&out.stderr).unwrap()["stage"].clone();
        assert_eq!(
            stage,
            if cfg!(feature = "xa") {
                "xa_permissions"
            } else {
                "transaction_mode"
            }
        );
        assert_eq!(snapshot(base), before);
        no_connections(&listeners);
    }
    let mut config = original;
    config["xa_permissions"] = serde_json::json!({"check_timeout_ms":2000});
    fs::write(&host, serde_json::to_vec(&config).unwrap()).unwrap();
    let before = snapshot(base);
    let out = execute(&client, &host, &["--check-config"], true);
    assert_eq!(out.status.code(), Some(78));
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&out.stderr).unwrap()["stage"],
        "xa_permissions"
    );
    assert_eq!(snapshot(base), before);
    no_connections(&listeners);
}
