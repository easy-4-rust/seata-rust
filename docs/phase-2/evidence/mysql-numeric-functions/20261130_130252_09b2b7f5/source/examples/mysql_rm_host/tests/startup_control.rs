//! 真实 MySQL 和受控无应答 TC 下，启动请求与资源清理的独立证明。
#![allow(clippy::unwrap_used)]
use seata_mysql_rm_host::{HostCommand, HostConfig, HostError, HostStartupControl, MySqlRmHost};
use seata_rm::{FileBranchStore, JournalOptions};
use sqlx::{
    mysql::{MySqlConnectOptions, MySqlSslMode},
    Connection, MySqlConnection,
};
use std::{
    path::{Path, PathBuf},
    time::Duration,
};
use tokio::{
    io::AsyncReadExt,
    net::{TcpListener, TcpStream},
    time::{sleep, timeout},
};

async fn sessions(admin: &mut MySqlConnection) -> i64 {
    sqlx::query_scalar("SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='startup_control_host'")
        .fetch_one(admin).await.unwrap()
}
fn documents(
    out: &Path,
    endpoint: std::net::SocketAddr,
    metrics: std::net::SocketAddr,
    database_port: u16,
) -> HostConfig {
    let mut client: serde_json::Value = serde_json::from_slice(include_bytes!(
        "../../../crates/seata_client/tests/data/client_config.json"
    ))
    .unwrap();
    client["roles"] = "rm".into();
    client["startup_timeout_ms"] = 1500.into();
    client["network"]["endpoint"] = endpoint.to_string().into();
    let host = serde_json::json!({"schema_version":1,"database":{"host":"127.0.0.1","port":database_port,
        "user":"startup_control_host","password_env":"SEATA_MYSQL_PASSWORD","database":"admission","jdbc_profile":1,
        "maximum_connections":2,"acquire_timeout_ms":2000,"operation_timeout_ms":5000,"no_auto_value_on_zero":false,
        "tls":{"mode":"insecure_loopback"}},"journal":{"path":out.join("branches.log"),"max_branches":16,
        "max_file_bytes":1048576,"max_record_bytes":65536,"max_leases":16},
        "metrics":{"address":metrics.to_string(),"token_env":"SEATA_STARTUP_TOKEN"}});
    std::fs::create_dir_all(out).unwrap();
    let cp = out.join("client.json");
    let hp = out.join("host.json");
    std::fs::write(&cp, serde_json::to_vec(&client).unwrap()).unwrap();
    std::fs::write(&hp, serde_json::to_vec(&host).unwrap()).unwrap();
    let HostCommand::Run(args) = HostCommand::parse([
        "--client-config".into(),
        cp.into_os_string(),
        "--host-config".into(),
        hp.into_os_string(),
    ])
    .unwrap() else {
        panic!("run required")
    };
    HostConfig::load(&args).unwrap()
}
async fn unused_address() -> std::net::SocketAddr {
    TcpListener::bind("127.0.0.1:0")
        .await
        .unwrap()
        .local_addr()
        .unwrap()
}
fn clean(error: &HostError, stage: &str) {
    let value = error.diagnostic();
    assert_eq!(value["stage"], stage);
    for key in [
        "client_cleanup_failed",
        "database_cleanup_failed",
        "metrics_cleanup_failed",
    ] {
        assert_eq!(value[key], false);
    }
}
#[tokio::test]
#[ignore = "需要控制器的独占 MySQL、迁移及最终存活握手"]
async fn owned_startup_cleanup_cases() {
    let out = PathBuf::from(std::env::var("SEATA_STARTUP_OUT").unwrap());
    let password = std::env::var("SEATA_MYSQL_PASSWORD").unwrap();
    assert_eq!(password, "seata-mysql-fixture-only");
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(3306)
        .username("root")
        .password(&password)
        .database("admission")
        .ssl_mode(MySqlSslMode::Disabled);
    let mut admin = MySqlConnection::connect_with(&options).await.unwrap();
    let mut observer = MySqlConnection::connect_with(&options).await.unwrap();
    sqlx::raw_sql(&format!("CREATE USER 'startup_control_host'@'%' IDENTIFIED BY '{password}'; GRANT ALL PRIVILEGES ON admission.* TO 'startup_control_host'@'%';"))
        .execute(&mut admin).await.unwrap();
    let mut results = Vec::new();
    for mode in [
        "preclosed",
        "binding_cancel",
        "registration_cancel",
        "connection_failed",
    ] {
        let folder = out.join(mode);
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let metrics = unused_address().await;
        let port = if mode == "connection_failed" {
            unused_address().await.port()
        } else {
            3306
        };
        let config = documents(&folder, listener.local_addr().unwrap(), metrics, port);
        let control = HostStartupControl::new();
        if mode == "preclosed" {
            assert!(control.close());
            assert!(!control.clone().close());
            let error = MySqlRmHost::start_controlled(config, control.clone())
                .await
                .err()
                .unwrap();
            clean(&error, "startup_cancelled");
            assert!(control.is_closed());
        } else if mode == "binding_cancel" {
            sqlx::raw_sql("LOCK TABLES seata_rs_at_resource_binding WRITE")
                .execute(&mut admin)
                .await
                .unwrap();
            let task = tokio::spawn(MySqlRmHost::start_controlled(config, control.clone()));
            timeout(Duration::from_secs(5),async {
                loop {
                    let blocked:i64=sqlx::query_scalar("SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='startup_control_host' AND PROCESSLIST_STATE LIKE '%lock%' AND PROCESSLIST_INFO LIKE '%seata_rs_at_resource_binding%'")
                        .fetch_one(&mut observer).await.unwrap();
                    if blocked>0 {break;}sleep(Duration::from_millis(10)).await;
                }
            }).await.unwrap();
            let mut closing = Box::pin(control.cancel_and_wait(
                async { task.await.unwrap() },
                HostError::process_failure("startup_cancelled"),
            ));
            assert!(timeout(Duration::from_millis(30), &mut closing)
                .await
                .is_err());
            assert!(control.is_closed());
            assert!(sessions(&mut observer).await > 0);
            sqlx::raw_sql("UNLOCK TABLES")
                .execute(&mut admin)
                .await
                .unwrap();
            clean(
                &timeout(Duration::from_secs(3), closing).await.unwrap(),
                "startup_cancelled",
            );
        } else if mode == "registration_cancel" {
            let task = tokio::spawn(MySqlRmHost::start_controlled(config, control.clone()));
            let (mut peer, _) = timeout(Duration::from_secs(5), listener.accept())
                .await
                .unwrap()
                .unwrap();
            let mut header = [0u8; 7];
            peer.read_exact(&mut header).await.unwrap();
            assert_eq!(&header[..2], &[0xda, 0xda]);
            let length = u32::from_be_bytes(header[3..7].try_into().unwrap()) as usize;
            assert!((16..=65536).contains(&length));
            let mut frame = vec![0; length];
            frame[..7].copy_from_slice(&header);
            peer.read_exact(&mut frame[7..]).await.unwrap();
            std::fs::write(folder.join("registration.bin"), frame).unwrap();
            assert!(control.close());
            let error = timeout(Duration::from_secs(4), task)
                .await
                .unwrap()
                .unwrap()
                .err()
                .unwrap();
            clean(&error, "client_start");
            let mut byte = [0];
            assert_eq!(
                timeout(Duration::from_secs(2), peer.read(&mut byte))
                    .await
                    .unwrap()
                    .unwrap(),
                0
            );
            drop(
                FileBranchStore::open(
                    folder.join("branches.log"),
                    JournalOptions::new(16, 1048576, 65536, 16).unwrap(),
                )
                .await
                .unwrap(),
            );
        } else {
            let error = MySqlRmHost::start_controlled(config, control.clone())
                .await
                .err()
                .unwrap();
            clean(&error, "database_connect");
            assert!(control.is_finished());
        }
        timeout(Duration::from_secs(2), async {
            while sessions(&mut observer).await != 0 {
                sleep(Duration::from_millis(10)).await;
            }
        })
        .await
        .unwrap();
        assert!(timeout(Duration::from_millis(100), listener.accept())
            .await
            .is_err());
        assert!(TcpStream::connect(metrics).await.is_err());
        assert!(TcpListener::bind(metrics).await.is_ok());
        if mode != "registration_cancel" {
            assert!(!folder.join("branches.log").exists());
        }
        let error = MySqlRmHost::start_controlled(
            documents(
                &folder.join("reuse"),
                listener.local_addr().unwrap(),
                metrics,
                3306,
            ),
            control,
        )
        .await
        .err()
        .unwrap();
        assert_eq!(
            error.diagnostic()["stage"],
            if mode == "connection_failed" {
                "startup_control_used"
            } else {
                "startup_cancelled"
            }
        );
        results.push(serde_json::json!({"mode":mode,"runtime_sessions_after":0,"metrics_unbound":true,"no_new_registration":true,
            "journal_reopened":mode=="registration_cancel","blocked_cancel_wait":mode=="binding_cancel"}));
    }
    std::fs::write(out.join("passed.json"),serde_json::to_vec(&serde_json::json!({"pid":std::process::id(),"cases":results,"runtime_still_alive":true})).unwrap()).unwrap();
    timeout(Duration::from_secs(45), async {
        while !out.join("release").exists() {
            sleep(Duration::from_millis(50)).await;
        }
    })
    .await
    .unwrap();
    admin.close().await.unwrap();
    observer.close().await.unwrap();
}
