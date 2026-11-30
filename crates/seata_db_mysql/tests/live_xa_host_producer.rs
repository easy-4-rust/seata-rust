//! 原 TC/XA 生产者只持有原 TM；Prepared 后退出 RM，由正常宿主处理原回调。
#![cfg(feature = "xa")]
#![allow(clippy::unwrap_used)]
#[path = "support/xa_managed_fixture.rs"]
mod fixture;
#[path = "support/java_transport_tls.rs"]
mod java_transport_tls;
#[path = "support/xa_end_observation.rs"]
mod xa_end_observation;
use seata_at::SqlRecognizerFactory;
use seata_datasource::FieldValue;
use seata_rm::{
    BranchPhase, BranchResource, FileBranchStore, JournalOptions, ResourceCatalog, ResourceManager,
};
use seata_tm::{TmOperation, TransactionCompletion, TransactionConfig, TransactionManager};
use std::time::Duration;

async fn run(rollback: bool) {
    let mode = std::env::var("SEATA_XA_HOST_CASE").unwrap();
    assert!(matches!(mode.as_str(), "normal" | "recover"));
    let (mut admin, source, adapter) = fixture::seed().await;
    adapter.verify_binding().await.unwrap();
    let store = FileBranchStore::open(
        fixture::folder("producer-journal").join("branches.log"),
        JournalOptions::new(32, 1048576, 65536, 32).unwrap(),
    )
    .await
    .unwrap();
    let catalog = ResourceCatalog::new(4, 32767).unwrap();
    catalog.register(adapter.clone()).unwrap();
    let rm = java_transport_tls::rm(ResourceManager::builder(
        fixture::pool(std::env::var("SEATA_RM_ENDPOINT").unwrap().parse().unwrap()),
        fixture::registration(true),
        catalog,
        store.clone(),
    ))
    .build()
    .unwrap();
    let tm = java_transport_tls::tm(TransactionManager::builder(
        fixture::pool(std::env::var("SEATA_TM_ENDPOINT").unwrap().parse().unwrap()),
        fixture::registration(true),
    ))
    .request_timeout(Duration::from_secs(15))
    .build()
    .unwrap();
    let config = TransactionConfig::builder("native-managed-xa-host".into())
        .transaction_timeout(Duration::from_secs(120))
        .build()
        .unwrap();
    let mut global = tm.begin(&config).await.unwrap();
    let xid = global.xid().clone();
    let mut local = adapter
        .register_and_start(&rm.client(), xid.as_str(), None)
        .await
        .unwrap();
    let receipt = local.registered_branch().clone();
    let identity = receipt.identity().clone();
    local
        .execute(
            &SqlRecognizerFactory::recognize("INSERT INTO xa_managed(id,v) VALUES(?,?)").unwrap(),
            &[FieldValue::Signed(1), FieldValue::Signed(42)],
        )
        .await
        .unwrap();
    let prepared = local.prepare().await.unwrap();
    assert_eq!(prepared.identity(), &identity);
    assert!(fixture::business(&mut admin).await.is_empty());
    rm.shutdown().await.unwrap();
    // 真正关闭原 RM 后才发布屏障；保留原 TM 和 Prepared，不让生产者代替宿主处理回调。
    let proof = fixture::folder("proof");
    fixture::record(
        "platform-prepared",
        serde_json::json!({"xid":xid.as_str(),"branch_id":identity.branch_id().to_string(),"resource_id":adapter.key().resource_id(),"branch_type":3,"phase":if rollback{"Rollback"}else{"Commit"},"producer_rm_shutdown":true}),
    );
    std::fs::write(
        proof.join("platform-prepared.ready"),
        b"prepared-original-branch\n",
    )
    .unwrap();
    let deadline = tokio::time::Instant::now() + Duration::from_secs(120);
    while !proof.join("platform-prepared.resume").exists() {
        assert!(tokio::time::Instant::now() < deadline);
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
    assert_eq!(
        std::fs::read(proof.join("platform-prepared.resume")).unwrap(),
        b"resume-original-branch\n"
    );
    let operation = if rollback {
        TmOperation::Rollback
    } else {
        TmOperation::Commit
    };
    let opposite = if rollback {
        TmOperation::Commit
    } else {
        TmOperation::Rollback
    };
    let sampler = tm.metrics_sampler();
    let before = sampler.snapshot(operation);
    let started = tokio::time::Instant::now();
    let result = if rollback {
        global.rollback().await
    } else {
        global.commit().await
    };
    fixture::record(
        "original-java-xa-end-result",
        serde_json::json!({"schema_version":1,"operation":format!("{operation:?}"),"xid":xid.as_str(),"request_timeout_ms":15000,"elapsed_ms":started.elapsed().as_millis(),"observation":xa_end_observation::end_observation(&result),"metrics_before":xa_end_observation::metrics_observation(before),"metrics_after":xa_end_observation::metrics_observation(sampler.snapshot(operation)),"opposite_metrics":xa_end_observation::metrics_observation(sampler.snapshot(opposite))}),
    );
    let observed = match result {
        Ok(TransactionCompletion::Observed { outcome, .. }) => {
            Some(format!("{:?}", outcome.status()))
        }
        _ => None,
    };
    let expected = if rollback { "Rollbacked" } else { "Committed" };
    if mode == "normal" {
        assert_eq!(observed.as_deref(), Some(expected));
    }
    let deadline = tokio::time::Instant::now() + Duration::from_secs(25);
    loop {
        let remaining:i64=sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM global_table WHERE xid=?)+(SELECT COUNT(*) FROM branch_table WHERE xid=?)").bind(xid.as_str()).bind(xid.as_str()).fetch_one(&mut admin).await.unwrap();
        if remaining == 0 {
            break;
        }
        assert!(tokio::time::Instant::now() < deadline);
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
    assert_eq!(
        store
            .metrics_sampler()
            .snapshot(if rollback {
                BranchPhase::Rollback
            } else {
                BranchPhase::Commit
            })
            .journal_pending,
        0
    );
    let rows = fixture::business(&mut admin).await;
    assert_eq!(rows, if rollback { vec![] } else { vec![(1, 42)] });
    assert!(sqlx::raw_sql("XA RECOVER")
        .fetch_all(&mut admin)
        .await
        .unwrap()
        .is_empty());
    let common = serde_json::json!({"mode":mode,"xid":xid.as_str(),"branch_id":identity.branch_id().to_string(),"resource_id":adapter.key().resource_id(),"branch_type":3,"lock_key":null,"application_data":null,"phase":if rollback{"Rollback"}else{"Commit"},"global_status":observed,"initial_global_status":observed,"expected_tc_terminal":expected,"journal":"ExternalHost","business":rows,"prepared_remaining":0,"phase_one_reports":0,"client_end_requests":1,"finished_inferred_as_success":false,"producer_rm_shutdown":true});
    fixture::record(
        if mode == "normal" {
            "original-java-xa"
        } else {
            "original-java-xa-fault"
        },
        common,
    );
    tm.shutdown().await.unwrap();
    source.close().await.unwrap();
}

#[tokio::test]
#[ignore = "requires owned MySQL, original TC and real normal XA host"]
async fn original_java_tc_commits_managed_xa_original_branch() {
    run(false).await;
}
#[tokio::test]
#[ignore = "requires owned MySQL, original TC and real normal XA host"]
async fn original_java_tc_rolls_back_managed_xa_original_branch() {
    run(true).await;
}
