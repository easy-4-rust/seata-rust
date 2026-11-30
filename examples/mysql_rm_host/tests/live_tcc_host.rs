//! 正常 TCC 宿主与独立阶段一生产者；控制器负责原 TC、强杀及物理终态核验。
#![cfg(feature = "tcc")]
#![allow(clippy::unwrap_used)]
#[path = "../../../crates/seata_db_mysql/tests/support/tcc_managed_fixture.rs"]
mod fixture;
use seata_db_mysql::MySqlTccResourceManager;
use seata_mysql_rm_host::{HostCommand, HostConfig, HostTccAction, MySqlRmHost};
use seata_rm::{BranchResource, FileBranchStore, JournalOptions, ResourceCatalog, ResourceManager};
use seata_tm::{TransactionConfig, TransactionManager};
use std::{path::PathBuf, sync::Arc, time::Duration};

const NAMES: [&str; 2] = ["tcc-host-static", "tcc-host-reporting"];

fn registration() -> seata_transport::RegistrationIdentity {
    seata_transport::RegistrationIdentity::new(
        "1.1.0".into(),
        std::env::var("SEATA_TCC_HOST_APPLICATION_ID").unwrap(),
        "rm-group".into(),
        Some("rm-public-fixture".into()),
    )
    .unwrap()
}

fn out() -> PathBuf {
    let out = PathBuf::from(std::env::var_os("SEATA_TCC_HOST_OUT").unwrap());
    assert!(out.is_absolute());
    #[cfg(windows)]
    assert!(out.starts_with("D:/codex-builds") || out.starts_with("E:/codex-builds"));
    #[cfg(not(windows))]
    assert!(out.starts_with("/seata-owned-runtime"));
    std::fs::create_dir_all(&out).unwrap();
    out
}
fn save(name: &str, value: serde_json::Value) {
    std::fs::write(out().join(name), serde_json::to_vec_pretty(&value).unwrap()).unwrap();
}
async fn marker(name: &str) {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(180);
    while !out().join(name).is_file() {
        assert!(
            tokio::time::Instant::now() < deadline,
            "missing controller marker: {name}"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

#[tokio::test]
#[ignore = "requires exclusively owned original TC and independently controlled normal host"]
async fn original_tc_two_action_producer() {
    assert_eq!(std::env::var("SEATA_MYSQL_DATABASE").unwrap(), "admission");
    let (mut admin, source, unused) = fixture::seed().await;
    drop(unused);
    sqlx::raw_sql("DROP TABLE IF EXISTS seata_rs_tcc_context_v1")
        .execute(&mut admin)
        .await
        .unwrap();
    sqlx::raw_sql(include_str!(
        "../../../crates/seata_db_mysql/migrations/020_seata_rs_tcc_context_v1.sql"
    ))
    .execute(&mut admin)
    .await
    .unwrap();
    let managers = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let manager = MySqlTccResourceManager::new(
                source.clone(),
                name.into(),
                Arc::new(fixture::Action::default()),
            )
            .unwrap();
            Arc::new(if index == 1 {
                manager.with_context_reporting()
            } else {
                manager
            })
        })
        .collect::<Vec<_>>();
    let catalog = ResourceCatalog::new(2, 32767).unwrap();
    for manager in &managers {
        catalog.register(manager.clone()).unwrap();
    }
    let rm = ResourceManager::builder(
        fixture::pool(std::env::var("SEATA_RM_ENDPOINT").unwrap().parse().unwrap()),
        registration(),
        catalog,
        FileBranchStore::open(
            out().join("producer.log"),
            JournalOptions::new(16, 1048576, 65536, 16).unwrap(),
        )
        .await
        .unwrap(),
    )
    .request_timeout(Duration::from_secs(5))
    .build()
    .unwrap();
    let tm = TransactionManager::builder(
        fixture::pool(std::env::var("SEATA_TM_ENDPOINT").unwrap().parse().unwrap()),
        registration(),
    )
    .request_timeout(Duration::from_secs(15))
    .build()
    .unwrap();
    let config = TransactionConfig::builder("normal-tcc-host".into())
        .transaction_timeout(Duration::from_secs(120))
        .build()
        .unwrap();
    let mut global = tm.begin(&config).await.unwrap();
    let mut branches = Vec::new();
    for (index, manager) in managers.iter().enumerate() {
        let app = fixture::app(index as i64 + 1);
        let receipt = manager
            .register_and_try(&rm.client(), global.xid().as_str(), Some(app.clone()))
            .await
            .unwrap();
        branches.push(serde_json::json!({"xid":receipt.identity().xid(),"branch_id":receipt.identity().branch_id().to_string(),"resource_id":manager.key().resource_id(),"application_data":app}));
    }
    assert_eq!(fixture::business(&mut admin).await, vec![(1, 7), (2, 7)]);
    rm.shutdown().await.unwrap();
    save(
        "tried.json",
        serde_json::json!({"pid":std::process::id(),"xid":global.xid().as_str(),"branches":branches,"try_committed":true,"producer_rm_closed":true}),
    );
    marker("end").await;
    let rollback = std::env::var("SEATA_TCC_HOST_DIRECTION").unwrap() == "rollback";
    let result = if rollback {
        global.rollback().await
    } else {
        global.commit().await
    };
    save(
        "end-result.json",
        serde_json::json!({"pid":std::process::id(),"result":format!("{result:?}"),"rollback":rollback}),
    );
    let deadline = tokio::time::Instant::now() + Duration::from_secs(75);
    loop {
        let remaining:i64=sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM global_table)+(SELECT COUNT(*) FROM branch_table)+(SELECT COUNT(*) FROM lock_table)").fetch_one(&mut admin).await.unwrap();
        if remaining == 0 {
            break;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "original two-action global did not converge"
        );
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
    let fence: Vec<(Vec<u8>, i64, u8)> = sqlx::query_as(
        "SELECT resource_id,branch_id,status FROM seata_rs_tcc_fence_v1 ORDER BY resource_id",
    )
    .fetch_all(&mut admin)
    .await
    .unwrap();
    assert_eq!(fence.len(), 2);
    assert!(fence
        .iter()
        .all(|(_, _, status)| *status == if rollback { 3 } else { 2 }));
    let business = fixture::business(&mut admin).await;
    assert_eq!(
        business,
        if rollback {
            vec![]
        } else {
            vec![(1, 14), (2, 14)]
        }
    );
    save(
        "completed.json",
        serde_json::json!({"pid":std::process::id(),"branches":branches,"fence":fence,"business":business}),
    );
    tm.shutdown().await.unwrap();
    source.close().await.unwrap();
}

#[tokio::test]
#[ignore = "requires exclusively owned deployment documents and controller lifetime"]
async fn serve_normal_tcc_host() {
    let role = std::env::var("SEATA_TCC_HOST_ROLE").unwrap();
    let config_path = out().join("host.json");
    let client_path = out().join("client.json");
    let HostCommand::Run(args) = HostCommand::parse([
        "--client-config".into(),
        client_path.into_os_string(),
        "--host-config".into(),
        config_path.into_os_string(),
    ])
    .unwrap() else {
        panic!("explicit documents required")
    };
    let config = HostConfig::load_tcc(&args).unwrap();
    let actions = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let binding =
                HostTccAction::new(name.into(), Arc::new(fixture::Action::default())).unwrap();
            if index == 1 {
                binding.with_context_reporting()
            } else {
                binding
            }
        })
        .collect();
    let host = MySqlRmHost::start_tcc(config, actions).await.unwrap();
    save(
        &format!("{role}-started.json"),
        serde_json::json!({"pid":std::process::id(),"probe":host.local_addr().to_string(),"actions":NAMES}),
    );
    marker(&format!("{role}-stop")).await;
    host.shutdown().await.unwrap();
    save(
        &format!("{role}-stopped.json"),
        serde_json::json!({"pid":std::process::id(),"shutdown_completed":true}),
    );
}
