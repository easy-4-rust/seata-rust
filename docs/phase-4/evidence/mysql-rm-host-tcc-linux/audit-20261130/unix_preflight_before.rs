//! 显式业务绑定与模式边界必须在数据库/TC/日志 I/O 前拒绝错误。
#![cfg(feature = "tcc")]
#![allow(clippy::unwrap_used)]
#[path = "support/tcc_trap_action.rs"]
mod trap;
use seata_mysql_rm_host::{HostArguments, HostCommand, HostConfig, HostTccAction, MySqlRmHost};
use std::{
    ffi::OsString,
    fs,
    net::TcpListener,
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc,
    },
};

fn args(client: &Path, host: &Path) -> HostArguments {
    match HostCommand::parse([
        OsString::from("--client-config"),
        client.as_os_str().to_owned(),
        OsString::from("--host-config"),
        host.as_os_str().to_owned(),
    ])
    .unwrap()
    {
        HostCommand::Run(args) => args,
        _ => panic!("explicit host documents required"),
    }
}

#[test]
fn action_names_preserve_exact_supported_identity_without_executing_business() {
    let action = Arc::new(trap::TccTrapAction::default());
    for name in [String::new(), "one,two".into(), "x".repeat(513)] {
        assert!(HostTccAction::new(name, action.clone()).is_err());
    }
    for name in ["one;two".into(), "原动作".into(), "x".repeat(512)] {
        let bound = HostTccAction::new(name, action.clone())
            .unwrap()
            .with_context_reporting();
        assert!(!format!("{bound:?}").contains("原动作"));
    }
    assert_eq!(action.calls(), 0);
}

#[tokio::test]
async fn tcc_configuration_and_binding_rejections_do_not_connect_or_open_journal() {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    #[cfg(windows)]
    let root = PathBuf::from("E:/codex-builds");
    #[cfg(not(windows))]
    let root = PathBuf::from(
        std::env::var_os("SEATA_PREFLIGHT_TEST_ROOT").expect("owned component mount required"),
    );
    assert!(root.is_absolute());
    let folder = root.join(format!(
        "tcc-host-preflight-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    fs::create_dir_all(&folder).unwrap();
    let sockets: Vec<_> = (0..3)
        .map(|_| {
            let s = TcpListener::bind("127.0.0.1:0").unwrap();
            s.set_nonblocking(true).unwrap();
            s
        })
        .collect();
    let mut client: serde_json::Value = serde_json::from_slice(include_bytes!(
        "../../../crates/seata_client/tests/data/client_config.json"
    ))
    .unwrap();
    client["roles"] = "rm".into();
    client["network"]["endpoint"] = sockets[1].local_addr().unwrap().to_string().into();
    let client_path = folder.join("client.json");
    fs::write(&client_path, serde_json::to_vec(&client).unwrap()).unwrap();
    let host_path = folder.join("host.json");
    let journal = folder.join("branches.log");
    let marker = b"opaque existing journal must remain unchanged";
    fs::write(&journal, marker).unwrap();
    std::env::set_var("SEATA_TCC_PREFLIGHT_PASSWORD", "owned-preflight-password");
    std::env::set_var(
        "SEATA_TCC_PREFLIGHT_TOKEN",
        "owned-tcc-preflight-token-1234567890",
    );
    let host = serde_json::json!({"schema_version":1,"transaction_mode":"tcc",
        "database":{"host":"127.0.0.1","port":sockets[0].local_addr().unwrap().port(),"user":"preflight","password_env":"SEATA_TCC_PREFLIGHT_PASSWORD","database":"tcc_host","maximum_connections":2,"acquire_timeout_ms":100,"operation_timeout_ms":100,"no_auto_value_on_zero":false,"tls":{"mode":"insecure_loopback"}},
        "journal":{"path":journal,"max_branches":16,"max_file_bytes":1048576,"max_record_bytes":65536,"max_leases":16},
        "metrics":{"address":sockets[2].local_addr().unwrap().to_string(),"token_env":"SEATA_TCC_PREFLIGHT_TOKEN"}});
    fs::write(&host_path, serde_json::to_vec(&host).unwrap()).unwrap();
    let arguments = args(&client_path, &host_path);
    assert_eq!(
        HostConfig::load(&arguments).err().unwrap().diagnostic()["stage"],
        "tcc_embedding_required"
    );
    let action = Arc::new(trap::TccTrapAction::default());
    let config = || HostConfig::load_tcc(&arguments).unwrap();
    assert_eq!(
        MySqlRmHost::start(config())
            .await
            .err()
            .unwrap()
            .diagnostic()["stage"],
        "tcc_actions_required"
    );
    assert_eq!(
        MySqlRmHost::start_tcc(config(), vec![])
            .await
            .err()
            .unwrap()
            .diagnostic()["stage"],
        "tcc_actions"
    );
    let duplicate = vec![
        HostTccAction::new("same".into(), action.clone()).unwrap(),
        HostTccAction::new("same".into(), action.clone()).unwrap(),
    ];
    assert_eq!(
        MySqlRmHost::start_tcc(config(), duplicate)
            .await
            .err()
            .unwrap()
            .diagnostic()["stage"],
        "tcc_action_duplicate"
    );
    let excessive = (0..17)
        .map(|n| HostTccAction::new(format!("action-{n}"), action.clone()).unwrap())
        .collect();
    assert_eq!(
        MySqlRmHost::start_tcc(config(), excessive)
            .await
            .err()
            .unwrap()
            .diagnostic()["stage"],
        "tcc_actions"
    );
    for field in ["jdbc_profile", "at_permissions", "xa_permissions", "pool"] {
        let mut value = host.clone();
        match field {
            "jdbc_profile" => value["database"][field] = 1.into(),
            "at_permissions" => {
                value[field] =
                    serde_json::json!({"business_tables":["accounts"],"check_timeout_ms":1000})
            }
            "xa_permissions" => value[field] = serde_json::json!({"check_timeout_ms":1000}),
            _ => value["database"]["maximum_connections"] = 1.into(),
        }
        fs::write(&host_path, serde_json::to_vec(&value).unwrap()).unwrap();
        assert!(HostConfig::load_tcc(&arguments).is_err(), "{field}");
    }
    let mut at = host.clone();
    at["transaction_mode"] = "at".into();
    at["database"]["jdbc_profile"] = 1.into();
    fs::write(&host_path, serde_json::to_vec(&at).unwrap()).unwrap();
    assert!(HostConfig::load_tcc(&arguments).is_err());
    let at = HostConfig::load(&arguments).unwrap();
    assert_eq!(
        MySqlRmHost::start_tcc(
            at,
            vec![HostTccAction::new("valid".into(), action.clone()).unwrap()]
        )
        .await
        .err()
        .unwrap()
        .diagnostic()["stage"],
        "transaction_mode"
    );
    assert_eq!(fs::read(&journal).unwrap(), marker);
    assert_eq!(action.calls(), 0);
    for socket in sockets {
        assert_eq!(
            socket.accept().unwrap_err().kind(),
            std::io::ErrorKind::WouldBlock
        );
    }
}
