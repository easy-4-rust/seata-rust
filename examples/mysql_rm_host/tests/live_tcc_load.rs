//! 正常 TCC 宿主的连续负载；原 TC、数据库和独立观测由自有运行器提供。
#![cfg(feature = "tcc")]
#![allow(clippy::unwrap_used)]
#[path = "../../../crates/seata_db_mysql/tests/support/tcc_dynamic_action.rs"]
mod dynamic;
#[path = "../../../crates/seata_db_mysql/tests/support/tcc_managed_fixture.rs"]
mod fixture;
#[path = "support/tcc_load_parameters.rs"]
mod parameters;
#[path = "support/tcc_host_transport.rs"]
mod transport;

use parameters::TccLoadParameters;
use seata_db_mysql::{MySqlDataSource, MySqlTccResourceManager};
use seata_mysql_rm_host::{HostCommand, HostConfig, HostTccAction, MySqlRmHost};
use seata_rm::{
    BranchIdentity, BranchPhase, BranchRecordState, BranchResource, FileBranchStore,
    JournalOptions, ResourceCatalog, ResourceManager,
};
use seata_tcc::TccBusinessAction;
use seata_tm::{TransactionConfig, TransactionManager};
use serde_json::{json, Value};
use std::{
    io::{BufRead, Write},
    path::PathBuf,
    sync::Arc,
    time::Duration,
};
use tokio::sync::{mpsc, Barrier, Mutex};

const NAMES: [&str; 4] = [
    "tcc-load-delayed-static",
    "tcc-load-delayed-reporting",
    "tcc-load-immediate-static",
    "tcc-load-immediate-reporting",
];

fn action(index: usize) -> Arc<dyn TccBusinessAction> {
    if index % 2 == 0 {
        Arc::new(fixture::Action::default())
    } else {
        Arc::new(dynamic::TccDynamicAction {
            immediate: index >= 2,
            precision_only: false,
            catch_report_error: false,
            failure_mode: None,
        })
    }
}

fn folder() -> PathBuf {
    let path = PathBuf::from(std::env::var_os("SEATA_TCC_LOAD_OUT").unwrap());
    assert!(path.is_absolute());
    #[cfg(windows)]
    assert!(path.starts_with("D:/codex-builds") || path.starts_with("E:/codex-builds"));
    #[cfg(not(windows))]
    assert!(path.starts_with("/seata-owned-runtime"));
    assert!(path.is_dir());
    path
}

fn save(name: &str, value: Value) {
    let path = folder().join(name);
    assert!(!path.exists(), "load handoff must be immutable: {name}");
    let temporary = path.with_extension("tmp");
    std::fs::write(&temporary, serde_json::to_vec_pretty(&value).unwrap()).unwrap();
    std::fs::rename(temporary, path).unwrap();
}

fn append(name: &str, value: &Value) {
    let mut file = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(folder().join(name))
        .unwrap();
    serde_json::to_writer(&mut file, value).unwrap();
    file.write_all(b"\n").unwrap();
    file.sync_data().unwrap();
}

async fn marker(name: &str, budget: Duration) {
    let deadline = tokio::time::Instant::now() + budget;
    while !folder().join(name).is_file() {
        assert!(
            tokio::time::Instant::now() < deadline,
            "load controller marker deadline"
        );
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
}

fn registration() -> seata_transport::RegistrationIdentity {
    seata_transport::RegistrationIdentity::new(
        "1.1.0".into(),
        std::env::var("SEATA_TCC_HOST_APPLICATION_ID").unwrap(),
        "rm-group".into(),
        Some("rm-public-fixture".into()),
    )
    .unwrap()
}

#[tokio::test]
#[ignore = "requires owned sustained-load controller, original TC and TLS database"]
async fn serve_sustained_tcc_host() {
    assert!(std::env::var_os("SEATA_TCC_WRITER_PASSWORD").is_none());
    let HostCommand::Run(args) = HostCommand::parse([
        "--client-config".into(),
        folder().join("client.json").into_os_string(),
        "--host-config".into(),
        folder().join("host.json").into_os_string(),
    ])
    .unwrap() else {
        panic!("explicit load host documents required")
    };
    let config = HostConfig::load_tcc(&args).unwrap();
    let actions = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let binding = HostTccAction::new(name.into(), action(index)).unwrap();
            if index % 2 == 1 {
                binding.with_context_reporting()
            } else {
                binding
            }
        })
        .collect();
    let host = MySqlRmHost::start_tcc(config, actions).await.unwrap();
    save(
        "host-started.json",
        json!({"pid":std::process::id(),"probe":host.local_addr().to_string(),"actions":NAMES}),
    );
    marker("stop", Duration::from_secs(7800)).await;
    host.shutdown().await.unwrap();
    let path = folder().join("host.log");
    let before = std::fs::read(&path).unwrap();
    let reopened = FileBranchStore::open(
        path.clone(),
        JournalOptions::new(40000, 134217728, 65536, 64).unwrap(),
    )
    .await
    .unwrap();
    let ledger =
        std::io::BufReader::new(std::fs::File::open(folder().join("replay-ledger.jsonl")).unwrap());
    let mut branches = 0;
    for line in ledger.lines() {
        let record: Value = serde_json::from_str(&line.unwrap()).unwrap();
        let phase = if record["rollback"].as_bool().unwrap() {
            BranchPhase::Rollback
        } else {
            BranchPhase::Commit
        };
        for branch in record["branches"].as_array().unwrap() {
            let key = seata_transport::ResourceKey::new(
                seata_protocol::BranchType::Tcc,
                branch["resource"].as_str().unwrap().into(),
            )
            .unwrap();
            let identity = BranchIdentity::new(
                record["xid"].as_str().unwrap().into(),
                branch["branch_id"].as_str().unwrap().parse().unwrap(),
                key,
                Some(branch["registration_data"].as_str().unwrap().into()),
            )
            .unwrap();
            assert_eq!(
                reopened.lease(identity, phase).await.unwrap().state(),
                Some(BranchRecordState::Completed)
            );
            branches += 1;
        }
    }
    assert!(branches > 0);
    assert_eq!(before, std::fs::read(path).unwrap());
    save(
        "host-stopped.json",
        json!({"pid":std::process::id(),"shutdown_completed":true,"replayed_completed_branches":branches,"replay_bytes_unchanged":true}),
    );
}

#[tokio::test]
#[ignore = "requires independent four-global SQL acknowledgements for every load round"]
async fn original_tc_sustained_tcc_producer() {
    let seconds = std::env::var("SEATA_TCC_LOAD_SECONDS")
        .unwrap()
        .parse()
        .unwrap();
    let maximum = std::env::var("SEATA_TCC_LOAD_MAXIMUM")
        .unwrap()
        .parse()
        .unwrap();
    let plan = TccLoadParameters::new(seconds, 2000, maximum).unwrap();
    let (mut admin, original, unused) = fixture::seed().await;
    drop(unused);
    original.close().await.unwrap();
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
    save("schema-ready.json", json!({"pid":std::process::id()}));
    marker("grants-ready", Duration::from_secs(90)).await;
    let options = fixture::owned_mysql::options_for_user(
        None,
        "tcc_tls_writer".into(),
        std::env::var("SEATA_TCC_WRITER_PASSWORD").unwrap(),
    )
    .pool_limits(16, Duration::from_secs(5))
    .unwrap()
    .operation_timeout(Duration::from_secs(10))
    .unwrap();
    let source = MySqlDataSource::connect(options).await.unwrap();
    let managers = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let manager =
                MySqlTccResourceManager::new(source.clone(), name.into(), action(index)).unwrap();
            Arc::new(if index % 2 == 1 {
                manager.with_context_reporting()
            } else {
                manager
            })
        })
        .collect::<Vec<_>>();
    let producer_store = FileBranchStore::open(
        folder().join("producer.log"),
        JournalOptions::new(40000, 134217728, 65536, 64).unwrap(),
    )
    .await
    .unwrap();
    let tm = Arc::new(
        transport::TccHostTransport::tm(
            TransactionManager::builder(
                fixture::pool(std::env::var("SEATA_TM_ENDPOINT").unwrap().parse().unwrap()),
                registration(),
            )
            .request_timeout(Duration::from_secs(15)),
        )
        .build()
        .unwrap(),
    );
    save(
        "producer-started.json",
        json!({"pid":std::process::id(),"peer_trust_binding":tm.peer_trust_binding().unwrap()}),
    );
    marker("start", Duration::from_secs(90)).await;
    let admin = Arc::new(Mutex::new(admin));
    let started = tokio::time::Instant::now();
    let mut rounds = 0u64;
    while started.elapsed() < plan.duration && rounds * 4 < plan.maximum_globals {
        let round_started = tokio::time::Instant::now();
        let barrier = Arc::new(Barrier::new(5));
        let (sender, mut receiver) = mpsc::channel(4);
        let mut tasks = tokio::task::JoinSet::new();
        for worker in 0..4u64 {
            let tm = tm.clone();
            let source_managers = managers.clone();
            let store = producer_store.clone();
            let barrier = barrier.clone();
            let sender = sender.clone();
            let admin = admin.clone();
            tasks.spawn(async move {
                let sequence = rounds * 4 + worker;
                let immediate = worker % 2 == 1;
                let rollback = worker >= 2;
                let offset = if immediate { 2 } else { 0 };
                let catalog = ResourceCatalog::new(2, 32767).unwrap();
                for manager in &source_managers[offset..offset + 2] { catalog.register(manager.clone()).unwrap(); }
                let rm = transport::TccHostTransport::rm(ResourceManager::builder(
                    fixture::pool(std::env::var("SEATA_RM_ENDPOINT").unwrap().parse().unwrap()), registration(), catalog, store
                ).request_timeout(Duration::from_secs(10))).build().unwrap();
                let config = TransactionConfig::builder(format!("tcc-load-{sequence}"))
                    .transaction_timeout(Duration::from_secs(120)).build().unwrap();
                let mut global = tm.begin(&config).await.unwrap();
                let xid = global.xid().as_str().to_owned();
                let mut branches = Vec::new();
                for (index, manager) in source_managers[offset..offset + 2].iter().enumerate() {
                    let id = (sequence * 2 + index as u64 + 1) as i64;
                    let app = fixture::app(id);
                    let receipt = manager.register_and_try(&rm.client(), &xid, Some(app.clone())).await.unwrap();
                    branches.push(json!({"branch_id":receipt.identity().branch_id().to_string(),"resource":manager.key().resource_id(),"id":id,"registration_data":app}));
                }
                rm.shutdown().await.unwrap();
                let mut record = json!({"sequence":sequence,"round":rounds,"worker":worker,"xid":xid,"immediate":immediate,"rollback":rollback,"branches":branches,"producer_rm_closed":true});
                sender.send(record.clone()).await.unwrap();
                barrier.wait().await;
                let end = if rollback { global.rollback().await } else { global.commit().await };
                record["end_result"] = format!("{end:?}").into();
                let deadline = tokio::time::Instant::now() + Duration::from_secs(75);
                loop {
                    let mut connection = admin.lock().await;
                    let remaining:i64 = sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM global_table WHERE xid=?)+(SELECT COUNT(*) FROM branch_table WHERE xid=?)")
                        .bind(&xid).bind(&xid).fetch_one(&mut *connection).await.unwrap();
                    let states:Vec<u8> = sqlx::query_scalar("SELECT status FROM seata_rs_tcc_fence_v1 WHERE xid=? ORDER BY resource_id")
                        .bind(xid.as_bytes()).fetch_all(&mut *connection).await.unwrap();
                    let business:Vec<(i32,i32)> = sqlx::query_as("SELECT id,v FROM tcc_managed WHERE id IN (?,?) ORDER BY id")
                        .bind((sequence*2+1) as i32).bind((sequence*2+2) as i32).fetch_all(&mut *connection).await.unwrap();
                    drop(connection);
                    let expected = if rollback { vec![] } else { vec![((sequence*2+1) as i32,14),((sequence*2+2) as i32,18)] };
                    if remaining==0 && states==vec![if rollback {3} else {2};2] && business==expected {
                        record["fence"] = json!(states);record["business"] = json!(business);break;
                    }
                    assert!(tokio::time::Instant::now()<deadline,"original load transaction did not converge");
                    tokio::time::sleep(Duration::from_millis(25)).await;
                }
                record
            });
        }
        drop(sender);
        let mut prepared = Vec::new();
        for _ in 0..4 {
            tokio::select! {
                record = receiver.recv() => prepared.push(record.unwrap()),
                failed = tasks.join_next() => panic!("load worker stopped before phase-one barrier: {failed:?}"),
            }
        }
        save(
            &format!("probe-request-{rounds}.json"),
            json!({"round":rounds,"globals":prepared,"elapsed_ms":started.elapsed().as_millis()}),
        );
        marker(&format!("ack-{rounds}"), Duration::from_secs(75)).await;
        barrier.wait().await;
        while let Some(result) = tasks.join_next().await {
            let mut record = result.unwrap();
            record["elapsed_ms"] = json!(started.elapsed().as_millis());
            append("transactions.jsonl", &record);
        }
        rounds += 1;
        save(
            &format!("progress-{rounds:05}.json"),
            json!({"pid":std::process::id(),"rounds":rounds,"globals":rounds*4,"elapsed_ms":started.elapsed().as_millis(),"producer_journal_bytes":std::fs::metadata(folder().join("producer.log")).unwrap().len()}),
        );
        tokio::time::sleep(plan.round_interval.saturating_sub(round_started.elapsed())).await;
    }
    assert!(
        started.elapsed() >= plan.duration,
        "bounded transaction capacity reached before duration"
    );
    let elapsed = started.elapsed().as_millis();
    let tm = Arc::try_unwrap(tm).ok().unwrap();
    tm.shutdown().await.unwrap();
    source.close().await.unwrap();
    save(
        "completed.json",
        json!({"pid":std::process::id(),"rounds":rounds,"globals":rounds*4,"duration_ms":elapsed,"requested_seconds":seconds,"maximum_globals":maximum,"producer_journal_bytes":std::fs::metadata(folder().join("producer.log")).unwrap().len()}),
    );
}
