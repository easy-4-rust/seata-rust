//! 静态轮转配置在读取秘密及创建输出前判定；实际文件 I/O 另有进程与组件测试。
#![allow(clippy::unwrap_used)]
use std::{
    fs,
    path::PathBuf,
    process::{Command, Stdio},
    time::{Duration, Instant},
};

#[test]
fn rotation_budget_is_checked_without_creating_directory_or_reading_secrets() {
    let root = PathBuf::from(format!(
        "D:/codex-builds/rotation-config-{}",
        std::process::id()
    ));
    fs::create_dir_all(&root).unwrap();
    let client = root.join("client.json");
    let host = root.join("host.json");
    let logs = root.join("new-log-directory");
    fs::write(
        &client,
        include_bytes!("../../../crates/seata_client/tests/data/client_config.json"),
    )
    .unwrap();
    let mut document = serde_json::json!({"schema_version":1,
        "database":{"host":"127.0.0.1","port":9,"user":"root","password_env":"SEATA_ROTATION_MISSING_PASSWORD","database":"test","jdbc_profile":1,
            "maximum_connections":2,"acquire_timeout_ms":100,"operation_timeout_ms":100,"no_auto_value_on_zero":false,"tls":{"mode":"insecure_loopback"}},
        "journal":{"path":root.join("branches.log"),"max_branches":16,"max_file_bytes":1048576,"max_record_bytes":65536,"max_leases":16},
        "metrics":{"address":"127.0.0.1:0","token_env":"SEATA_ROTATION_MISSING_TOKEN"},
        "structured_logs":{"path":logs,"capacity":16,"maximum_record_bytes":4096,"maximum_file_bytes":4096,"records_per_sync":64,"sync_interval_ms":100,"shutdown_timeout_ms":1000}});
    for (files, bytes, stage) in [
        (0, 4096, "structured_logging"),
        (1, 4096, "structured_logging"),
        (65, 4096, "structured_logging"),
        (2, 1073741824, "structured_logging"),
        (2, 4096, "environment"),
        (64, 4096, "environment"),
    ] {
        document["structured_logs"]["rotation_files"] = serde_json::json!(files);
        document["structured_logs"]["maximum_file_bytes"] = serde_json::json!(bytes);
        fs::write(&host, serde_json::to_vec(&document).unwrap()).unwrap();
        let mut child = Command::new(env!("CARGO_BIN_EXE_seata-mysql-rm-host"))
            .args([
                "--client-config".as_ref(),
                client.as_os_str(),
                "--host-config".as_ref(),
                host.as_os_str(),
            ])
            .env_remove("SEATA_ROTATION_MISSING_PASSWORD")
            .env_remove("SEATA_ROTATION_MISSING_TOKEN")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        let deadline = Instant::now() + Duration::from_secs(10);
        while child.try_wait().unwrap().is_none() {
            if Instant::now() >= deadline {
                child.kill().unwrap();
                panic!("owned static-config child exceeded deadline");
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let output = child.wait_with_output().unwrap();
        assert_eq!(output.status.code(), Some(78));
        assert!(output.stdout.is_empty());
        let error: serde_json::Value = serde_json::from_slice(&output.stderr).unwrap();
        assert_eq!(error["stage"], stage);
        assert!(!logs.exists());
        assert!(!root.join("branches.log").exists());
    }
}
