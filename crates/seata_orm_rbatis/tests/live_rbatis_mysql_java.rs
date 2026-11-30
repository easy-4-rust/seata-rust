//! 首期 SQL 支持矩阵：正式准备、原子 checksum、原 TC 提交及补偿。
#![allow(clippy::unwrap_used, clippy::expect_used)]
#[cfg(feature = "experimental_changed_commit")]
#[path = "support/batch_cases.rs"]
mod batch_cases;
#[cfg(feature = "experimental_changed_commit")]
#[path = "support/entity.rs"]
mod entity_cases;
#[cfg(feature = "experimental_changed_commit")]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
#[cfg(feature = "experimental_changed_commit")]
#[path = "support/page_checks.rs"]
mod page_checks;
#[cfg(feature = "experimental_changed_commit")]
#[path = "support/read_checks.rs"]
mod rbatis_read_checks;
#[cfg(feature = "experimental_changed_commit")]
fn matrix() -> serde_json::Value {
    if std::env::var_os("SEATA_ORM_BATCH_MODE").is_some() {
        return serde_json::from_str(include_str!("data/batch_entity_cases.json")).unwrap();
    }
    serde_json::from_str(include_str!("data/entity_cases.json")).unwrap()
}
#[cfg(feature = "experimental_changed_commit")]
#[tokio::test]
async fn rbatis_generated_writes_are_classified_without_interpolating_bindings() {
    let data: serde_json::Value =
        serde_json::from_str(include_str!("data/batch_entity_cases.json")).unwrap();
    assert_eq!(data["accepted"].as_array().unwrap().len(), 7);
    for case in data["accepted"].as_array().unwrap() {
        let id = case["id"].as_str().unwrap();
        let plans = if id.starts_with("batch_") {
            batch_cases::plans(id).await
        } else {
            vec![entity_cases::plan(id).await]
        };
        assert_eq!(
            plans.len(),
            case["statements"].as_u64().unwrap_or(1) as usize
        );
        for plan in plans {
            assert_eq!(plan.recognizer().table_name(), "orm_items");
            assert!(!plan.recognizer().sql().contains("new ?"));
        }
    }
}
#[cfg(feature = "experimental_changed_commit")]
#[tokio::test]
#[ignore = "requires owned MySQL step 7/offset 3; native_rbatis_mysql.py --batches"]
async fn native_batch_receipts_and_failure_are_real() {
    let out = std::path::PathBuf::from(std::env::var("SEATA_ORM_BATCH_LOCAL_OUT").unwrap());
    std::fs::create_dir_all(&out).unwrap();
    let mut admin = owned_mysql::admin().await;
    batch_cases::setup(&mut admin).await;
    let source = seata_db_mysql::MySqlDataSource::connect(
        owned_mysql::options(None)
            .operation_timeout(std::time::Duration::from_secs(15))
            .unwrap(),
    )
    .await
    .unwrap();
    let executor = batch_cases::BatchObserver::new(seata_orm_rbatis::RbatisMySqlExecutor::new(
        source.begin().await.unwrap(),
    ));
    let (affected, model) = batch_cases::apply("batch_generated", &executor).await;
    assert_eq!(affected, 3);
    let data: serde_json::Value =
        serde_json::from_str(include_str!("data/batch_entity_cases.json")).unwrap();
    let expected = data["accepted"]
        .as_array()
        .unwrap()
        .iter()
        .find(|c| c["id"] == "batch_generated")
        .unwrap();
    assert_eq!(model["model_rows"], expected["native_expected"]);
    executor
        .into_inner()
        .into_transaction()
        .rollback()
        .await
        .unwrap();
    std::fs::write(
        out.join("batch-local.json"),
        serde_json::to_vec_pretty(&model).unwrap(),
    )
    .unwrap();
    batch_cases::failure(&source, &mut admin, &out).await;
    source.close().await.unwrap();
}
#[cfg(feature = "experimental_changed_commit")]
mod native {
    use super::{entity_cases, matrix, owned_mysql};
    use seata_at::MySqlJdbcProfile;
    use seata_db_mysql::{MySqlDataSource, MySqlDataSourceManager};
    use seata_orm_rbatis::RbatisMySqlExecutor;
    use seata_protocol::{v1::FrameLimits, GlobalStatus, PayloadLimits};
    use seata_rm::{
        BranchResource, FileBranchStore, JournalOptions, ResourceCatalog, ResourceManager,
    };
    use seata_tm::{TransactionConfig, TransactionManager};
    use seata_transport::{
        ConnectionConfig, ConnectionPoolConfig, ReconnectPolicy, RegistrationIdentity,
    };
    use sha2::{Digest, Sha256};
    use std::{
        path::{Path, PathBuf},
        sync::Arc,
        time::Duration,
    };
    use tokio::time::{sleep, Instant};

    fn pool(endpoint: &str) -> ConnectionPoolConfig {
        ConnectionPoolConfig::new(
            endpoint.parse().unwrap(),
            ConnectionConfig::new(
                FrameLimits::new(
                    65536,
                    32767,
                    128,
                    PayloadLimits::new(65536, 512, 1024, 16).unwrap(),
                )
                .unwrap(),
                64,
                Duration::from_secs(10),
                Duration::from_secs(10),
            )
            .unwrap(),
            1,
            64,
            ReconnectPolicy::new(
                Duration::from_millis(50),
                Duration::from_millis(200),
                Duration::from_secs(1),
            )
            .unwrap(),
        )
        .unwrap()
    }
    fn save(out: &Path, name: &str, value: serde_json::Value) {
        std::fs::write(out.join(name), serde_json::to_vec_pretty(&value).unwrap()).unwrap();
    }
    async fn signal(out: &Path, name: &str) {
        let deadline = Instant::now() + Duration::from_secs(60);
        while !out.join(name).exists() {
            assert!(
                Instant::now() < deadline,
                "missing matrix observation {name}"
            );
            sleep(Duration::from_millis(20)).await;
        }
    }
    async fn rows(admin: &mut sqlx::MySqlConnection) -> serde_json::Value {
        let data:Vec<String>=sqlx::query_scalar("SELECT CAST(JSON_ARRAY(CAST(id AS CHAR),v,note,CAST(amount AS CHAR),HEX(bytes),payload) AS CHAR) FROM orm_items ORDER BY id").fetch_all(admin).await.unwrap();
        serde_json::Value::Array(
            data.into_iter()
                .map(|v| serde_json::from_str(&v).unwrap())
                .collect(),
        )
    }

    #[tokio::test]
    #[ignore = "requires owned original Java TC and MySQL; run native_rbatis_mysql.py"]
    async fn original_java_tc_executes_rbatis_mysql() {
        tokio::time::timeout(Duration::from_secs(600), run())
            .await
            .unwrap();
    }
    async fn run() {
        let out = PathBuf::from(std::env::var("SEATA_SQL_MATRIX_OUT").unwrap());
        let commit = std::env::var("SEATA_SQL_MATRIX_DIRECTION").unwrap() == "commit";
        let mut admin = owned_mysql::admin().await;
        let source = MySqlDataSource::connect(
            owned_mysql::options(None)
                .with_java_tc_mysql_db_lock_profile()
                .require_at_jdbc_profile_binding()
                .operation_timeout(Duration::from_secs(15))
                .unwrap(),
        )
        .await
        .unwrap();
        let manager = Arc::new(
            MySqlDataSourceManager::new(source.clone(), MySqlJdbcProfile::Connector8Default)
                .unwrap(),
        );
        let catalog = ResourceCatalog::new(4, 32767).unwrap();
        catalog.register(manager.clone()).unwrap();
        let journal = FileBranchStore::open(
            out.join("branches.log"),
            JournalOptions::new(128, 8388608, 65536, 128).unwrap(),
        )
        .await
        .unwrap();
        let identity = RegistrationIdentity::new(
            "1.1.0".into(),
            "rbatis-entity-rust".into(),
            "cross_lock".into(),
            None,
        )
        .unwrap();
        let rm = ResourceManager::builder(
            pool(&std::env::var("SEATA_RM_ENDPOINT").unwrap()),
            identity.clone(),
            catalog,
            journal,
        )
        .request_timeout(Duration::from_secs(15))
        .callback_timeout(Duration::from_secs(20))
        .build()
        .unwrap();
        let tm = TransactionManager::builder(
            pool(&std::env::var("SEATA_TM_ENDPOINT").unwrap()),
            identity,
        )
        .request_timeout(Duration::from_secs(20))
        .build()
        .unwrap();
        let cfg = TransactionConfig::builder("rbatis-entity-mysql".into())
            .transaction_timeout(Duration::from_secs(90))
            .build()
            .unwrap();
        super::rbatis_read_checks::run(&source, &mut admin, &out).await;
        if std::env::var_os("SEATA_ORM_BATCH_MODE").is_some() {
            let history_before:(i64,i64)=sqlx::query_as("SELECT (SELECT COUNT(*) FROM seata_rs_at_branch_v1),(SELECT COUNT(*) FROM undo_log)").fetch_one(&mut admin).await.unwrap();
            super::batch_cases::failure(&source, &mut admin, &out).await;
            let history_after:(i64,i64)=sqlx::query_as("SELECT (SELECT COUNT(*) FROM seata_rs_at_branch_v1),(SELECT COUNT(*) FROM undo_log)").fetch_one(&mut admin).await.unwrap();
            assert_eq!(history_before, history_after);
            save(
                &out,
                "batch-failure-history.json",
                serde_json::json!([history_before, history_after]),
            );
            let counts:(i64,i64,i64,i64)=sqlx::query_as("SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM lock_table),(SELECT COUNT(*) FROM undo_log WHERE log_status=0)").fetch_one(&mut admin).await.unwrap();
            assert_eq!(counts, (0, 0, 0, 0));
            save(
                &out,
                "batch-failure-controls.json",
                serde_json::json!(counts),
            );
        }
        let data = matrix();
        for case in data["accepted"].as_array().unwrap() {
            let id = case["id"].as_str().unwrap();
            sqlx::raw_sql("DROP TABLE IF EXISTS orm_items; CREATE TABLE orm_items(id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,v INT NULL,note VARCHAR(64) NULL,amount DECIMAL(24,4) NOT NULL,bytes VARBINARY(16) NOT NULL,payload JSON NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=100; INSERT INTO orm_items VALUES(1,12,'one',12.3400,X'0100FF','{\"a\":1}'),(2,NULL,NULL,0.0000,X'','null')")
                .execute(&mut admin).await.unwrap();
            assert_eq!(rows(&mut admin).await, data["seed"]);
            let mut global = tm.begin(&cfg).await.unwrap();
            let xid = global.xid().clone();
            let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
            let (affected, model, executor) = if id.starts_with("batch_") {
                let observed = crate::batch_cases::BatchObserver::new(executor);
                let (affected, model) = crate::batch_cases::apply(id, &observed).await;
                (affected, model, observed.into_inner())
            } else {
                let (affected, model) = entity_cases::apply(id, &executor).await;
                (affected, model, executor)
            };
            let executor = if std::env::var_os("SEATA_RBATIS_NATIVE_PAGE").is_some() {
                super::page_checks::run(executor, &case["expected"], &out, id).await
            } else {
                executor
            };
            let local = executor.into_transaction();
            assert_eq!(
                rows(&mut admin).await,
                data["seed"],
                "uncommitted {id} leaked"
            );
            let checked = manager
                .prepare_transaction(local, &rm.client(), xid.as_str(), None)
                .await
                .unwrap()
                .lock_commit_preconditions()
                .await
                .unwrap();
            let receipt = checked
                .commit_changed_and_report(&manager, &rm.client())
                .await
                .unwrap();
            let branch = receipt.identity().branch_id();
            assert_eq!(rows(&mut admin).await, case["expected"], "phase one {id}");
            let witness: (Vec<u8>, Vec<u8>, u8, u8) = sqlx::query_as("SELECT u.rollback_info,b.undo_sha256,b.first_phase_committed,b.jdbc_profile FROM undo_log u JOIN seata_rs_at_branch_v1 b ON b.xid=CAST(u.xid AS BINARY) AND b.branch_id=u.branch_id WHERE u.xid=? AND u.branch_id=? AND u.log_status=0")
                .bind(xid.as_str()).bind(branch).fetch_one(&mut admin).await.unwrap();
            assert_eq!(Sha256::digest(&witness.0).to_vec(), witness.1);
            assert_eq!((witness.2, witness.3), (1, 1));
            std::fs::write(out.join(format!("{id}.undo.json")), &witness.0).unwrap();
            save(
                &out,
                &format!("{id}.held.json"),
                serde_json::json!({"id":id,"xid":xid.as_str(),"branch_id":branch,
                "resource":manager.key().resource_id(),"lock":receipt.lock_key(),"affected_rows":affected,"native_model":model,
                "phase_one":rows(&mut admin).await,"checksum_persisted":true}),
            );
            signal(&out, &format!("{id}.release")).await;
            if commit {
                global.commit().await.unwrap();
            } else {
                global.rollback().await.unwrap();
            }
            let deadline = Instant::now() + Duration::from_secs(30);
            while tm.get_status(&xid).await.unwrap().status() != GlobalStatus::Finished {
                assert!(Instant::now() < deadline);
                sleep(Duration::from_millis(20)).await;
            }
            assert_eq!(
                rows(&mut admin).await,
                if commit {
                    &case["expected"]
                } else {
                    &data["seed"]
                }
                .clone(),
                "final {id}"
            );
            save(
                &out,
                &format!("{id}.finished.json"),
                serde_json::json!({"id":id,"xid":xid.as_str(),"branch_id":branch,"rows":rows(&mut admin).await}),
            );
            signal(&out, &format!("{id}.ack")).await;
        }
        tm.shutdown().await.unwrap();
        rm.shutdown().await.unwrap();
        source.close().await.unwrap();
    }
}
