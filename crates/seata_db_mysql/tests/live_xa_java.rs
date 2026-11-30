//! 固定原 Java TC 的正常 XA 全局 Commit/Rollback，使用正式登记、持久控制和真实 MySQL。
#![cfg(feature = "xa")]
#![allow(clippy::unwrap_used)]
#[path = "support/xa_managed_fixture.rs"]
mod fixture;
use seata_at::SqlRecognizerFactory;
use seata_datasource::FieldValue;
use seata_protocol::GlobalStatus;
use seata_rm::{
    BranchPhase, BranchRecordState, BranchResource, FileBranchStore, JournalOptions,
    ResourceCatalog, ResourceManager,
};
use seata_tm::{
    TmError, TmOperation, TmOperationMetrics, TransactionCompletion, TransactionConfig,
    TransactionManager,
};
use std::time::Duration;

// 仅记录实际类型，不把状态缺失当成 UnknownOutcome，不签发任何恢复权限。
fn end_observation(result: &Result<TransactionCompletion, TmError>) -> serde_json::Value {
    match result {
        Ok(TransactionCompletion::Observed { xid, outcome }) => serde_json::json!({
            "kind":"observed", "xid":xid.as_str(), "status":format!("{:?}",outcome.status()),
            "status_code":outcome.status().to_java_v1(), "result_code":outcome.response().result_code.to_java_v1(),
            "exception_code":outcome.response().transaction_exception_code.to_java_v1(), "message":outcome.response().msg.as_deref()}),
        Err(TmError::UnknownOutcome {
            operation,
            xid,
            source,
            ..
        }) => serde_json::json!({
            "kind":"unknown", "operation":format!("{operation:?}"), "xid":xid.as_ref().map(seata_tm::Xid::as_str),
            "request_id":source.request_id(), "source_unknown":source.is_unknown_outcome()}),
        Err(TmError::DefiniteRejected {
            operation,
            xid,
            response,
            status,
            ..
        }) => serde_json::json!({
            "kind":"definite_rejected", "operation":format!("{operation:?}"), "xid":xid.as_ref().map(seata_tm::Xid::as_str),
            "status":status.map(|value|format!("{value:?}")), "status_code":status.map(GlobalStatus::to_java_v1),
            "result_code":response.result_code.to_java_v1(), "exception_code":response.transaction_exception_code.to_java_v1(),
            "message":response.msg.as_deref()}),
        Err(TmError::ProtocolFailure {
            operation,
            xid,
            may_have_effect,
            reason,
            source,
            ..
        }) => serde_json::json!({
            "kind":"protocol_failure", "operation":format!("{operation:?}"), "xid":xid.as_ref().map(seata_tm::Xid::as_str),
            "may_have_effect":may_have_effect, "reason":reason,
            "request_id":source.as_ref().and_then(|value|value.request_id()),
            "source_unknown":source.as_ref().map(|value|value.is_unknown_outcome())}),
        _ => serde_json::json!({"kind":"unexpected"}),
    }
}
fn metrics_observation(metrics: TmOperationMetrics) -> serde_json::Value {
    serde_json::json!({"active":metrics.active,"observed":metrics.observed,"tc_rejected":metrics.tc_rejected,
        "unknown":metrics.unknown,"not_sent":metrics.not_sent,"local_rejected":metrics.local_rejected,
        "cancelled":metrics.cancelled,"protocol_errors":metrics.protocol_errors})
}

#[test]
fn typed_rejected_end_preserves_finished_and_optional_message_without_claiming_success() {
    for message in [None, Some(String::new()), Some("original failure".into())] {
        let error = TmError::DefiniteRejected {
            operation: TmOperation::Rollback,
            xid: Some(seata_tm::Xid::parse("native:rejected".into()).unwrap()),
            response: Box::new(seata_protocol::transaction::AbstractTransactionResponse {
                result_code: seata_protocol::ResultCode::Failed,
                msg: message.clone(),
                transaction_exception_code: seata_protocol::TransactionExceptionCode::Unknown,
            }),
            status: Some(GlobalStatus::Finished),
            reported_begin: None,
        };
        let value = end_observation(&Err(error));
        assert_eq!(value["kind"], "definite_rejected");
        assert_eq!(value["operation"], "Rollback");
        assert_eq!(value["status_code"], 15);
        assert_eq!(value["result_code"], 0);
        assert_eq!(value["xid"], "native:rejected");
        assert_eq!(value["message"], serde_json::to_value(message).unwrap());
    }
}

#[test]
fn typed_protocol_failure_preserves_write_uncertainty_without_inventing_source() {
    let value = end_observation(&Err(TmError::ProtocolFailure {
        operation: TmOperation::Rollback,
        xid: Some(seata_tm::Xid::parse("native:protocol".into()).unwrap()),
        may_have_effect: true,
        reason: "invalid protocol response",
        source: None,
        recovery: None,
    }));
    assert_eq!(value["kind"], "protocol_failure");
    assert_eq!(value["operation"], "Rollback");
    assert_eq!(value["xid"], "native:protocol");
    assert_eq!(value["may_have_effect"], true);
    assert_eq!(value["reason"], "invalid protocol response");
    assert!(value["request_id"].is_null());
    assert!(value["source_unknown"].is_null());
    assert!(value.get("status_code").is_none());
}

async fn run(rollback: bool) {
    let fault = std::env::var("SEATA_XA_JAVA_FAULT").ok();
    let database_restart = matches!(fault.as_deref(), Some("restart" | "crash"));
    let (mut admin, source, adapter) = fixture::seed().await;
    let store = FileBranchStore::open(
        fixture::folder("java-journal").join("branches.log"),
        JournalOptions::new(32, 1048576, 65536, 32).unwrap(),
    )
    .await
    .unwrap();
    let catalog = ResourceCatalog::new(4, 32767).unwrap();
    catalog.register(adapter.clone()).unwrap();
    let rm = ResourceManager::builder(
        fixture::pool(std::env::var("SEATA_RM_ENDPOINT").unwrap().parse().unwrap()),
        fixture::registration(true),
        catalog,
        store.clone(),
    )
    .request_timeout(Duration::from_secs(3))
    .callback_timeout(Duration::from_secs(5))
    .build()
    .unwrap();
    let tm_request_timeout_ms = match std::env::var("SEATA_XA_TM_REQUEST_TIMEOUT_MS") {
        Err(std::env::VarError::NotPresent) => 15_000,
        Ok(value) => {
            let value = value.parse::<u64>().unwrap();
            assert!([5_000, 15_000, 30_000].contains(&value));
            value
        }
        Err(error) => panic!("invalid owned TM timeout environment: {error}"),
    };
    let tm = TransactionManager::builder(
        fixture::pool(std::env::var("SEATA_TM_ENDPOINT").unwrap().parse().unwrap()),
        fixture::registration(true),
    )
    .request_timeout(Duration::from_millis(tm_request_timeout_ms))
    .build()
    .unwrap();
    let config = TransactionConfig::builder("native-managed-xa".into())
        .transaction_timeout(Duration::from_secs(if database_restart { 180 } else { 60 }))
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
    assert_eq!(
        identity.resource().branch_type(),
        seata_protocol::BranchType::Xa
    );
    assert_eq!(receipt.lock_key(), None);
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
    if let Some(enabled) = std::env::var_os("SEATA_XA_PREPARED_HANDSHAKE") {
        assert_eq!(enabled, "1");
        assert!(
            !database_restart,
            "independent platform checkpoint cannot replace database restart control"
        );
        // 真实 Prepare 后停在原作用域，由外部独立 SQL 核对三分量和 TC 登记再释放。
        fixture::record(
            "platform-prepared",
            serde_json::json!({
            "xid":xid.as_str(), "branch_id":identity.branch_id().to_string(),
            "resource_id":adapter.key().resource_id(), "branch_type":3,
            "phase":if rollback {"Rollback"} else {"Commit"}}),
        );
        let proof = fixture::folder("proof");
        std::fs::write(
            proof.join("platform-prepared.ready"),
            b"prepared-original-branch\n",
        )
        .unwrap();
        let resumed = proof.join("platform-prepared.resume");
        let deadline = tokio::time::Instant::now() + Duration::from_secs(120);
        while !resumed.exists() {
            assert!(
                tokio::time::Instant::now() < deadline,
                "owned platform checkpoint not resumed"
            );
            tokio::time::sleep(Duration::from_millis(25)).await;
        }
        assert_eq!(std::fs::read(resumed).unwrap(), b"resume-original-branch\n");
    }
    if database_restart {
        // 只暂停已真实 Prepare 的原事务；外部运行器核对自有容器后重启同一实例。
        fixture::record(
            "before-database-restart",
            serde_json::json!({"mode":fault,"xid":xid.as_str(),"branch_id":identity.branch_id().to_string(),"resource_id":adapter.key().resource_id()}),
        );
        std::fs::write(
            fixture::folder("proof").join("database-checkpoint-ready"),
            b"prepared\n",
        )
        .unwrap();
        let resumed = fixture::folder("proof").join("database-resumed");
        let deadline = tokio::time::Instant::now() + Duration::from_secs(120);
        while !resumed.exists() {
            assert!(
                tokio::time::Instant::now() < deadline,
                "owned database restart not resumed"
            );
            tokio::time::sleep(Duration::from_millis(25)).await;
        }
        assert_eq!(std::fs::read(resumed).unwrap(), b"resume-original-branch\n");
        // 原观察连接已随数据库退出而关闭，恢复后使用新的独立观察会话。
        admin = fixture::owned_mysql::admin().await;
    }
    let phase = if rollback {
        BranchPhase::Rollback
    } else {
        BranchPhase::Commit
    };
    let expected = if rollback {
        GlobalStatus::Rollbacked
    } else {
        GlobalStatus::Committed
    };
    if let Some(mode) = &fault {
        assert!(matches!(
            mode.as_str(),
            "duplicate" | "reconnect" | "restart" | "crash"
        ));
    }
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
    let metrics_before = sampler.snapshot(operation);
    let end_started = tokio::time::Instant::now();
    let end = if rollback {
        global.rollback().await
    } else {
        global.commit().await
    };
    fixture::record(
        "original-java-xa-end-result",
        serde_json::json!({
        "schema_version":1,"operation":format!("{operation:?}"),"xid":xid.as_str(),
        "request_timeout_ms":tm_request_timeout_ms,"elapsed_ms":end_started.elapsed().as_millis(),
        "observation":end_observation(&end),"metrics_before":metrics_observation(metrics_before),
        "metrics_after":metrics_observation(sampler.snapshot(operation)),
        "opposite_metrics":metrics_observation(sampler.snapshot(opposite))}),
    );
    let observed = match end {
        Ok(TransactionCompletion::Observed { outcome, .. }) => Some(outcome.status()),
        other if fault.is_some() => {
            let _ = other;
            None
        }
        other => panic!("original XA global end unresolved: {other:?}"),
    };
    if fault.is_none() {
        assert_eq!(
            observed,
            Some(expected),
            "original Java TC did not confirm requested XA global direction"
        );
    }
    // 故障下只等待原 TC 自身的重试；客户端不重发 End，也不从 Finished 猜终态。
    let deadline = tokio::time::Instant::now() + Duration::from_secs(25);
    loop {
        let remaining:i64=sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM global_table WHERE xid=?)+(SELECT COUNT(*) FROM branch_table WHERE xid=?)").bind(xid.as_str()).bind(xid.as_str()).fetch_one(&mut admin).await.unwrap();
        if remaining == 0 {
            break;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "original TC did not remove original global/branch after retry"
        );
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
    let state = store.lease(identity.clone(), phase).await.unwrap().state();
    assert_eq!(state, Some(BranchRecordState::Completed));
    let rows = fixture::business(&mut admin).await;
    assert_eq!(rows, if rollback { vec![] } else { vec![(1, 42)] });
    assert!(sqlx::raw_sql("XA RECOVER")
        .fetch_all(&mut admin)
        .await
        .unwrap()
        .is_empty());
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    loop {
        let remaining:i64=sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM global_table WHERE xid=?)+(SELECT COUNT(*) FROM branch_table WHERE xid=?)+(SELECT COUNT(*) FROM lock_table WHERE xid=?)").bind(xid.as_str()).bind(xid.as_str()).bind(xid.as_str()).fetch_one(&mut admin).await.unwrap();
        if remaining == 0 {
            break;
        }
        assert!(tokio::time::Instant::now() < deadline);
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    if let Some(mode) = fault {
        fixture::record(
            "original-java-xa-fault",
            serde_json::json!({"mode":mode,"xid":xid.as_str(),"branch_id":identity.branch_id().to_string(),"resource_id":adapter.key().resource_id(),"branch_type":3,"lock_key":null,"application_data":null,"phase":if rollback{"Rollback"}else{"Commit"},"initial_global_status":observed.map(|v|format!("{v:?}")),"expected_tc_terminal":format!("{expected:?}"),"journal":"Completed","business":rows,"prepared_remaining":0,"phase_one_reports":0,"client_end_requests":1,"finished_inferred_as_success":false}),
        );
    } else {
        fixture::record(
            "original-java-xa",
            serde_json::json!({"xid":xid.as_str(),"branch_id":identity.branch_id().to_string(),"resource_id":adapter.key().resource_id(),"branch_type":3,"lock_key":null,"application_data":null,"phase":if rollback{"Rollback"}else{"Commit"},"global_status":format!("{:?}",observed.unwrap()),"journal":"Completed","business":rows,"prepared_remaining":0,"phase_one_reports":0}),
        );
    }
    rm.shutdown().await.unwrap();
    tm.shutdown().await.unwrap();
    source.close().await.unwrap();
}

#[tokio::test]
#[ignore = "requires pinned original Java TC and owned MySQL"]
async fn original_java_tc_commits_managed_xa_original_branch() {
    run(false).await;
}
#[tokio::test]
#[ignore = "requires pinned original Java TC and owned MySQL"]
async fn original_java_tc_rolls_back_managed_xa_original_branch() {
    run(true).await;
}
