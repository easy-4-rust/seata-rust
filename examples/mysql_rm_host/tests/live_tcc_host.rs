//! 正常 TCC 宿主与独立阶段一生产者；控制器负责原 TC、强杀及物理终态核验。
#![cfg(feature = "tcc")]
#![allow(clippy::unwrap_used)]
#[path = "../../../crates/seata_db_mysql/tests/support/tcc_dynamic_action.rs"]
mod dynamic;
#[path = "../../../crates/seata_db_mysql/tests/support/tcc_managed_fixture.rs"]
mod fixture;
#[path = "support/tcc_host_dynamic_action.rs"]
mod host_dynamic;
#[path = "support/tcc_host_transport.rs"]
mod transport;
use seata_db_mysql::MySqlTccResourceManager;
use seata_mysql_rm_host::{HostCommand, HostConfig, HostTccAction, MySqlRmHost};
use seata_protocol::{transaction::BranchRegisterRequest, BranchType};
use seata_rm::{BranchResource, FileBranchStore, JournalOptions, ResourceCatalog, ResourceManager};
use seata_tm::{TransactionConfig, TransactionManager};
use std::{path::PathBuf, sync::Arc, time::Duration};

const NAMES: [&str; 2] = ["tcc-host-static", "tcc-host-reporting"];

fn action(index: usize, report: Option<&str>) -> Arc<dyn seata_tcc::TccBusinessAction> {
    if index == 1 {
        if let Some(mode) = report {
            return Arc::new(host_dynamic::TccHostDynamicAction::new(mode == "immediate"));
        }
    }
    Arc::new(fixture::Action::default())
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
    let report_lost = std::env::var("SEATA_TCC_HOST_REPORT_LOST").is_ok();
    let report_cancel = std::env::var("SEATA_TCC_HOST_REPORT_CANCEL").is_ok();
    let report_rejected = std::env::var("SEATA_TCC_HOST_REPORT_REJECT").is_ok();
    let report_fault = report_lost || report_cancel || report_rejected;
    let context_report = std::env::var("SEATA_TCC_HOST_CONTEXT_REPORT").ok();
    assert!(context_report
        .as_deref()
        .is_none_or(|value| matches!(value, "immediate" | "delayed")));
    assert_eq!(std::env::var("SEATA_MYSQL_DATABASE").unwrap(), "admission");
    let (mut admin, mut source, unused) = fixture::seed().await;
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
    if let Ok(user) = std::env::var("SEATA_TCC_WRITER_USER") {
        save(
            "schema-ready.json",
            serde_json::json!({"pid":std::process::id()}),
        );
        marker("grants-ready").await;
        source.close().await.unwrap();
        source = seata_db_mysql::MySqlDataSource::connect(fixture::owned_mysql::options_for_user(
            None,
            user,
            std::env::var("SEATA_TCC_WRITER_PASSWORD").unwrap(),
        ))
        .await
        .unwrap();
    }
    let managers = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let manager = MySqlTccResourceManager::new(
                source.clone(),
                name.into(),
                action(index, context_report.as_deref()),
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
    let rm = transport::TccHostTransport::rm(
        ResourceManager::builder(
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
        .request_timeout(Duration::from_secs(if report_cancel { 30 } else { 5 })),
    )
    .build()
    .unwrap();
    let tm = transport::TccHostTransport::tm(
        TransactionManager::builder(
            fixture::pool(std::env::var("SEATA_TM_ENDPOINT").unwrap().parse().unwrap()),
            registration(),
        )
        .request_timeout(Duration::from_secs(15)),
    )
    .build()
    .unwrap();
    if let Some(binding) = tm.peer_trust_binding() {
        save(
            "producer-tc-tls.json",
            serde_json::json!({"peer_trust_binding":binding}),
        );
    }
    let config = TransactionConfig::builder("normal-tcc-host".into())
        .transaction_timeout(Duration::from_secs(120))
        .build()
        .unwrap();
    let mut global = tm.begin(&config).await.unwrap();
    let mut branches = Vec::new();
    for (index, manager) in managers.iter().enumerate() {
        let app = fixture::app(index as i64 + 1);
        let receipt = if report_cancel && index == 1 {
            let receipt = rm
                .client()
                .branch_register_with_receipt(BranchRegisterRequest {
                    xid: Some(global.xid().as_str().into()),
                    branch_type: BranchType::Tcc,
                    resource_id: Some(manager.key().resource_id().into()),
                    lock_key: None,
                    application_data: Some(app.clone()),
                })
                .await
                .unwrap();
            // 取消 Future 没有返回值；先保留 TC 正式回执，不能事后用裸字段重造。
            let retained = receipt.clone();
            let resource = manager.clone();
            let client = rm.client();
            let task = tokio::spawn(async move {
                resource
                    .try_registered_with_context(&client, retained)
                    .await
            });
            marker("cancel-try").await;
            assert!(
                !task.is_finished(),
                "Try completed before held-response cancellation"
            );
            task.abort();
            assert!(task.await.unwrap_err().is_cancelled());
            save(
                "try-cancelled.json",
                serde_json::json!({"task_cancelled":true,"branch_id":receipt.identity().branch_id().to_string(),"xid":receipt.identity().xid()}),
            );
            receipt
        } else {
            let attempted = manager
                .register_and_try(&rm.client(), global.xid().as_str(), Some(app.clone()))
                .await;
            if (report_lost || report_rejected) && index == 1 {
                let error = attempted.unwrap_err();
                let original = error.registered_branch().unwrap().clone();
                let seata_db_mysql::MySqlTccTryError::ContextReport {
                    source: reason,
                    context_report_started,
                    ..
                } = error
                else {
                    panic!("typed original report error lost")
                };
                assert!(context_report_started);
                let seata_db_mysql::MySqlTccContextReportError::Rpc(reason) = *reason else {
                    panic!("expected original report RPC failure")
                };
                assert_eq!(reason.is_unknown_outcome(), report_lost);
                if report_rejected {
                    assert!(matches!(
                        reason,
                        seata_rm::RmCallError::DefiniteRejected { .. }
                    ));
                }
                original
            } else {
                attempted.unwrap()
            }
        };
        let mut branch = serde_json::json!({"xid":receipt.identity().xid(),"branch_id":receipt.identity().branch_id().to_string(),"resource_id":manager.key().resource_id(),"application_data":app});
        if index == 1 {
            if let Some(mode) = context_report.as_deref() {
                let versions:Vec<(u16,Vec<u8>)>=sqlx::query_as("SELECT revision,application_data FROM seata_rs_tcc_context_v1 WHERE xid=? AND branch_id=? ORDER BY revision")
                    .bind(receipt.identity().xid().as_bytes()).bind(receipt.identity().branch_id()).fetch_all(&mut admin).await.unwrap();
                let reports = if mode == "immediate" && !report_fault {
                    2
                } else {
                    1
                };
                assert_eq!(
                    versions.len(),
                    reports + 1,
                    "normal host dynamic context report missing"
                );
                assert!(versions
                    .iter()
                    .enumerate()
                    .all(|(i, (revision, _))| usize::from(*revision) == i));
                let latest = String::from_utf8(versions.last().unwrap().1.clone()).unwrap();
                let tc_data: String = sqlx::query_scalar(
                    "SELECT application_data FROM branch_table WHERE branch_id=?",
                )
                .bind(receipt.identity().branch_id())
                .fetch_one(&mut admin)
                .await
                .unwrap();
                assert_eq!(
                    tc_data,
                    if report_rejected {
                        app.clone()
                    } else {
                        latest.clone()
                    }
                );
                if report_rejected {
                    branch["tc_application_data"] = tc_data.into();
                }
                assert_ne!(latest, app);
                branch["reported_application_data"] = latest.into();
                branch["reported_versions"] = serde_json::json!(versions
                    .into_iter()
                    .map(|(_, data)| String::from_utf8(data).unwrap())
                    .collect::<Vec<_>>());
                branch["context_report"] = mode.into();
            }
        }
        branches.push(branch);
    }
    assert_eq!(
        fixture::business(&mut admin).await,
        if report_fault {
            vec![(1, 7)]
        } else {
            vec![(1, 7), (2, 7)]
        }
    );
    rm.shutdown().await.unwrap();
    save(
        "tried.json",
        serde_json::json!({"pid":std::process::id(),"xid":global.xid().as_str(),"branches":branches,"try_committed":!report_fault,"report_error_unknown":report_lost,"report_definitely_rejected":report_rejected,"try_future_cancelled":report_cancel,"original_receipt_retained":true,"producer_rm_closed":true}),
    );
    marker("end").await;
    let rollback = std::env::var("SEATA_TCC_HOST_DIRECTION").unwrap() == "rollback";
    assert!(!report_fault || rollback);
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
    assert!(fence.iter().all(|(resource, _, status)| *status
        == if report_fault && resource == b"tcc-host-reporting" {
            4
        } else if rollback {
            3
        } else {
            2
        }));
    let business = fixture::business(&mut admin).await;
    assert_eq!(
        business,
        if rollback {
            vec![]
        } else {
            vec![(1, 14), (2, if context_report.is_some() { 18 } else { 14 })]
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
    let context_report = std::env::var("SEATA_TCC_HOST_CONTEXT_REPORT").ok();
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
                HostTccAction::new(name.into(), action(index, context_report.as_deref())).unwrap();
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

#[tokio::test]
#[ignore = "requires owned TLS server and external TC-contact trap"]
async fn tcc_database_tls_refusal_precedes_tc_and_journal() {
    let HostCommand::Run(args) = HostCommand::parse([
        "--client-config".into(),
        out().join("client.json").into_os_string(),
        "--host-config".into(),
        out().join("host.json").into_os_string(),
    ])
    .unwrap() else {
        panic!("explicit documents required")
    };
    let config = HostConfig::load_tcc(&args).unwrap();
    let actions = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let binding = HostTccAction::new(name.into(), action(index, None)).unwrap();
            if index == 1 {
                binding.with_context_reporting()
            } else {
                binding
            }
        })
        .collect();
    let error = match MySqlRmHost::start_tcc(config, actions).await {
        Ok(host) => {
            host.shutdown().await.unwrap();
            panic!("invalid TLS settings started TCC host")
        }
        Err(error) => error,
    };
    let diagnostic = error.diagnostic();
    assert_eq!(
        diagnostic,
        serde_json::json!({"schema_version":1,"event":"error","stage":"database_connect","exit_code":1,
        "client_cleanup_failed":false,"database_cleanup_failed":false,"metrics_cleanup_failed":false})
    );
    assert!(!out().join("host.log").exists());
    save("tls-refusal.json", diagnostic);
}

#[tokio::test]
#[ignore = "requires owned TC mTLS listener and independent native-byte observation"]
async fn tcc_tc_tls_refusal_precedes_registration_and_branch_state() {
    let HostCommand::Run(args) = HostCommand::parse([
        "--client-config".into(),
        out().join("client.json").into_os_string(),
        "--host-config".into(),
        out().join("host.json").into_os_string(),
    ])
    .unwrap() else {
        panic!("explicit documents required")
    };
    let config = HostConfig::load_tcc(&args).unwrap();
    let actions = NAMES
        .into_iter()
        .enumerate()
        .map(|(index, name)| {
            let binding = HostTccAction::new(name.into(), action(index, None)).unwrap();
            if index == 1 {
                binding.with_context_reporting()
            } else {
                binding
            }
        })
        .collect();
    let error = match MySqlRmHost::start_tcc(config, actions).await {
        Ok(host) => {
            host.shutdown().await.unwrap();
            panic!("invalid TC TLS settings started TCC host")
        }
        Err(error) => error,
    };
    let diagnostic = error.diagnostic();
    assert_eq!(
        diagnostic,
        serde_json::json!({"schema_version":1,"event":"error","stage":"client_start","exit_code":1,
        "client_cleanup_failed":false,"database_cleanup_failed":false,"metrics_cleanup_failed":false})
    );
    assert_eq!(std::fs::read(out().join("host.log")).unwrap(), b"SRMJNL01");
    save("tc-tls-refusal.json", diagnostic);
}
