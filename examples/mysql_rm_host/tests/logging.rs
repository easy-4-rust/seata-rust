//! 独立进程验证全局订阅器、真实文件同步与失败时的错误组合。
#![allow(clippy::unwrap_used)]
use seata_mysql_rm_host::{HostCommand, HostConfig, HostError};
use std::path::PathBuf;
#[cfg(windows)]
use std::{
    process::{Command, Stdio},
    time::{Duration, Instant},
};

#[cfg(windows)]
#[test]
fn logging_processes_flush_reject_conflict_and_preserve_independent_failures() {
    for mode in [
        "flush",
        "capacity",
        "combined",
        "conflict",
        "supervision",
        "rotation",
    ] {
        let path = PathBuf::from(format!(
            "D:/codex-builds/host-log-{}-{mode}",
            std::process::id()
        ));
        std::fs::create_dir_all(&path).unwrap();
        let mut child = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "owned_logging_case", "--ignored", "--nocapture"])
            .env("SEATA_LOG_CASE", mode)
            .env("SEATA_LOG_CASE_OUT", &path)
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        let deadline = Instant::now() + Duration::from_secs(15);
        while child.try_wait().unwrap().is_none() {
            if Instant::now() >= deadline {
                child.kill().unwrap();
                panic!("owned logging child exceeded deadline");
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let output = child.wait_with_output().unwrap();
        assert!(
            output.status.success(),
            "{mode}: {}",
            String::from_utf8_lossy(&output.stderr)
        );
        assert_eq!(std::fs::read(path.join("passed")).unwrap(), b"passed\n");
    }
}

#[tokio::test]
#[ignore = "由独立控制器提供唯一目录及进程级订阅器作用域"]
async fn owned_logging_case() {
    let mode = std::env::var("SEATA_LOG_CASE").unwrap();
    let out = PathBuf::from(std::env::var("SEATA_LOG_CASE_OUT").unwrap());
    let log = out.join("events.jsonl");
    let client = out.join("client.json");
    let host = out.join("host.json");
    std::fs::write(
        &client,
        include_bytes!("../../../crates/seata_client/tests/data/client_config.json"),
    )
    .unwrap();
    let mut settings = serde_json::json!({"schema_version":1,
        "database":{"host":"127.0.0.1","port":9,"user":"root","password_env":"SEATA_LOG_PASSWORD","database":"test","jdbc_profile":1,
            "maximum_connections":2,"acquire_timeout_ms":100,"operation_timeout_ms":100,"no_auto_value_on_zero":false,"tls":{"mode":"insecure_loopback"}},
        "journal":{"path":out.join("branches.log"),"max_branches":16,"max_file_bytes":1048576,"max_record_bytes":65536,"max_leases":16},
        "metrics":{"address":"127.0.0.1:0","token_env":"SEATA_LOG_TOKEN"},
        "structured_logs":{"path":log,"capacity":16,"maximum_record_bytes":8192,
            "maximum_file_bytes":if mode=="capacity"||mode=="combined"||mode=="supervision"{1}else if mode=="rotation"{512}else{1048576},
            "records_per_sync":64,"sync_interval_ms":60000,"shutdown_timeout_ms":1000}});
    if mode == "rotation" {
        settings["structured_logs"]["rotation_files"] = serde_json::json!(3);
    }
    std::fs::write(&host, serde_json::to_vec(&settings).unwrap()).unwrap();
    std::env::set_var("SEATA_LOG_PASSWORD", "private-host-log-password");
    std::env::set_var(
        "SEATA_LOG_TOKEN",
        "private-host-log-token-12345678901234567890",
    );
    let HostCommand::Run(args) = HostCommand::parse([
        "--client-config".into(),
        client.into_os_string(),
        "--host-config".into(),
        host.into_os_string(),
    ])
    .unwrap() else {
        panic!("run arguments required")
    };
    let mut config = HostConfig::load(&args).unwrap();
    assert!(!log.exists());
    if mode == "conflict" {
        tracing::subscriber::set_global_default(tracing::subscriber::NoSubscriber::default())
            .unwrap();
        let error = match config.start_process_logging().await {
            Err(e) => e,
            Ok(_) => panic!("existing subscriber must not be replaced"),
        };
        assert_eq!(error.diagnostic()["stage"], "structured_log_subscriber");
        assert!(error
            .diagnostic()
            .get("structured_logs_cleanup_failed")
            .is_none());
        assert!(std::fs::read(&log).unwrap().is_empty());
    } else {
        let mut logs = config.start_process_logging().await.unwrap().unwrap();
        if mode == "supervision" {
            use std::{
                future::Future,
                task::{Context, Poll, Waker},
            };
            let mut waiting = Box::pin(logs.wait_failure());
            assert!(matches!(
                waiting
                    .as_mut()
                    .poll(&mut Context::from_waker(Waker::noop())),
                Poll::Pending
            ));
            drop(waiting);
        }
        tracing::info!(target:"seata_tm::rpc",operation="Status",xid="tc:host-log",request_id=7,outcome="response","tm_rpc_outcome");
        if mode == "rotation" {
            for id in 8..=19 {
                tracing::info!(target:"seata_tm::rpc",operation="Status",xid="tc:host-log",request_id=id,outcome="response","tm_rpc_outcome");
            }
        }
        if mode == "supervision" {
            let error =
                tokio::time::timeout(std::time::Duration::from_secs(2), logs.wait_failure())
                    .await
                    .unwrap();
            assert_eq!(error.diagnostic()["stage"], "structured_log_worker");
            let final_error = logs.finish(Err(error)).await.unwrap_err().diagnostic();
            assert_eq!(final_error["stage"], "structured_log_worker");
            assert_eq!(final_error["structured_logs_cleanup_failed"], true);
            assert!(std::fs::read(&log).unwrap().is_empty());
            std::fs::write(out.join("passed"), b"passed\n").unwrap();
            return;
        }
        let result = logs
            .finish(if mode == "combined" {
                Err(HostError::process_failure("business_sentinel"))
            } else {
                Ok(())
            })
            .await;
        if mode == "rotation" {
            let report = result.unwrap();
            assert_eq!(report.written_records, 13);
            assert_eq!(report.synchronized_records, 13);
            let files = std::fs::read_dir(&log)
                .unwrap()
                .map(|e| e.unwrap().path())
                .collect::<Vec<_>>();
            assert_eq!(files.len(), 3);
            let mut retained = 0;
            for file in files {
                let bytes = std::fs::read(file).unwrap();
                assert!(bytes.len() <= 512 && bytes.ends_with(b"\n"));
                retained += bytes.len() as u64;
                for line in bytes.split(|b| *b == b'\n').filter(|b| !b.is_empty()) {
                    let value: serde_json::Value = serde_json::from_slice(line).unwrap();
                    assert_eq!(value["fields"]["xid"], "tc:host-log");
                }
            }
            assert!(report.written_bytes > retained);
        } else if mode == "flush" {
            let report = result.unwrap();
            assert_eq!(
                (
                    report.written_records,
                    report.synchronized_records,
                    report.sync_operations
                ),
                (1, 1, 1)
            );
            assert_eq!(report.written_bytes, std::fs::metadata(&log).unwrap().len());
            let record: serde_json::Value =
                serde_json::from_slice(&std::fs::read(&log).unwrap()).unwrap();
            assert_eq!(record["fields"]["xid"], "tc:host-log");
            assert!(!String::from_utf8_lossy(&std::fs::read(&log).unwrap())
                .contains("private-host-log"));
        } else {
            let error = result.unwrap_err().diagnostic();
            assert_eq!(
                error["stage"],
                if mode == "combined" {
                    "business_sentinel"
                } else {
                    "structured_log_shutdown"
                }
            );
            assert_eq!(error["structured_logs_cleanup_failed"], true);
            assert!(std::fs::read(&log).unwrap().is_empty());
        }
    }
    std::fs::write(out.join("passed"), b"passed\n").unwrap();
}
