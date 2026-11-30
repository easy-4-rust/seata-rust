//! TCC 部署只读绑定、可选 020、真实锁等待取消与连接退休。
#![cfg(feature = "tcc")]
#![allow(clippy::unwrap_used)]
#[path = "support/tcc_managed_fixture.rs"]
mod fixture;
use seata_db_mysql::{DbError, MySqlDataSource};
use sqlx::MySqlConnection;
use std::{path::PathBuf, time::Duration};

fn folder() -> PathBuf {
    assert_eq!(std::env::var("SEATA_TCC_BINDING_OWNED").unwrap(), "1");
    assert_eq!(std::env::var("SEATA_MYSQL_DATABASE").unwrap(), "admission");
    let folder = PathBuf::from(std::env::var_os("SEATA_TCC_OUT").unwrap());
    assert!(folder.is_absolute());
    #[cfg(windows)]
    assert!(folder.starts_with("D:/codex-builds") || folder.starts_with("E:/codex-builds"));
    #[cfg(not(windows))]
    assert!(folder.starts_with("/seata-owned-runtime"));
    std::fs::create_dir_all(&folder).unwrap();
    folder
}
fn save(name: &str, value: serde_json::Value) {
    std::fs::write(
        folder().join(name),
        serde_json::to_vec_pretty(&value).unwrap(),
    )
    .unwrap();
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and D/E or mounted owned output"]
async fn static_and_reporting_binding_validate_exact_schema_without_writes() {
    folder();
    let (mut admin, source, resource) = fixture::seed().await;
    drop(resource);
    sqlx::raw_sql("DROP TABLE IF EXISTS seata_rs_tcc_context_v1")
        .execute(&mut admin)
        .await
        .unwrap();
    source.verify_tcc_binding(false).await.unwrap();
    assert!(source.verify_tcc_binding(true).await.is_err());
    sqlx::raw_sql(include_str!(
        "../migrations/020_seata_rs_tcc_context_v1.sql"
    ))
    .execute(&mut admin)
    .await
    .unwrap();
    source.verify_tcc_binding(true).await.unwrap();
    let mut cases = Vec::new();
    for (label,alter,restore,static_valid) in [
        ("fence_column","ALTER TABLE seata_rs_tcc_fence_v1 ADD COLUMN unexpected INT NULL","ALTER TABLE seata_rs_tcc_fence_v1 DROP COLUMN unexpected",false),
        ("context_column","ALTER TABLE seata_rs_tcc_context_v1 ADD COLUMN unexpected INT NULL","ALTER TABLE seata_rs_tcc_context_v1 DROP COLUMN unexpected",true),
        ("fence_default","ALTER TABLE seata_rs_tcc_fence_v1 ALTER COLUMN schema_version SET DEFAULT 2","ALTER TABLE seata_rs_tcc_fence_v1 ALTER COLUMN schema_version SET DEFAULT 1",false),
        ("fence_engine","ALTER TABLE seata_rs_tcc_fence_v1 ENGINE=MyISAM","ALTER TABLE seata_rs_tcc_fence_v1 ENGINE=InnoDB",false),
        ("fence_trigger","CREATE TRIGGER tcc_probe_fence BEFORE INSERT ON seata_rs_tcc_fence_v1 FOR EACH ROW SET NEW.status=NEW.status","DROP TRIGGER tcc_probe_fence",false),
        ("context_trigger","CREATE TRIGGER tcc_probe_context BEFORE INSERT ON seata_rs_tcc_context_v1 FOR EACH ROW SET NEW.schema_version=NEW.schema_version","DROP TRIGGER tcc_probe_context",true),
    ] {
        sqlx::raw_sql(alter).execute(&mut admin).await.unwrap();
        let static_ok=source.verify_tcc_binding(false).await.is_ok();
        let reporting_rejected=source.verify_tcc_binding(true).await.is_err();
        sqlx::raw_sql(restore).execute(&mut admin).await.unwrap();
        assert_eq!(static_ok,static_valid,"{label}");assert!(reporting_rejected,"{label}");
        source.verify_tcc_binding(false).await.unwrap();source.verify_tcc_binding(true).await.unwrap();
        cases.push(serde_json::json!({"name":label,"static_passed":static_ok,"reporting_rejected":reporting_rejected,"restored":true}));
    }
    let rows:i64=sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM seata_rs_tcc_fence_v1)+(SELECT COUNT(*) FROM seata_rs_tcc_context_v1)+(SELECT COUNT(*) FROM tcc_managed)").fetch_one(&mut admin).await.unwrap();
    assert_eq!(rows, 0);
    source.close().await.unwrap();
    save(
        "binding-schema.json",
        serde_json::json!({"missing_context_rejected":true,"legacy_without_context_passed":true,"cases":cases,"business_and_control_rows":rows}),
    );
}

async fn pending(admin: &mut MySqlConnection) -> u64 {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(10);
    loop {
        let ids:Vec<u64>=sqlx::query_scalar("SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.metadata_locks l JOIN performance_schema.threads t ON l.OWNER_THREAD_ID=t.THREAD_ID WHERE l.OBJECT_SCHEMA=DATABASE() AND l.OBJECT_NAME='seata_rs_tcc_fence_v1' AND l.LOCK_STATUS='PENDING' AND t.PROCESSLIST_ID IS NOT NULL").fetch_all(&mut *admin).await.unwrap();
        if let [id] = ids.as_slice() {
            return *id;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "original TCC binding did not wait on metadata lock"
        );
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and two actual metadata lock waits"]
async fn cancellation_and_deadline_retire_original_tcc_binding_connections() {
    folder();
    let (mut admin, initial, resource) = fixture::seed().await;
    drop(resource);
    initial.close().await.unwrap();
    let mut holder = fixture::owned_mysql::admin().await;
    let mut seen = Vec::new();
    for cancel in [true, false] {
        let source = MySqlDataSource::connect(
            fixture::owned_mysql::options(None)
                .pool_limits(1, Duration::from_secs(2))
                .unwrap()
                .operation_timeout(Duration::from_secs(if cancel { 15 } else { 2 }))
                .unwrap(),
        )
        .await
        .unwrap();
        sqlx::raw_sql("LOCK TABLES seata_rs_tcc_fence_v1 WRITE")
            .execute(&mut holder)
            .await
            .unwrap();
        let actor = source.clone();
        let task = tokio::spawn(async move { actor.verify_tcc_binding(false).await });
        let connection = pending(&mut admin).await;
        seen.push(connection);
        if cancel {
            task.abort();
            assert!(task.await.unwrap_err().is_cancelled());
        } else {
            assert!(matches!(
                task.await.unwrap(),
                Err(DbError::Deadline {
                    operation: "TCC deployment binding"
                })
            ));
        }
        sqlx::raw_sql("UNLOCK TABLES")
            .execute(&mut holder)
            .await
            .unwrap();
        // 数据源尚未关闭、也未再次取连接前，原失败连接必须已经退出服务端。
        let deadline = tokio::time::Instant::now() + Duration::from_secs(10);
        loop {
            let remaining: i64 = sqlx::query_scalar(
                "SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID=?",
            )
            .bind(connection)
            .fetch_one(&mut admin)
            .await
            .unwrap();
            if remaining == 0 {
                break;
            }
            assert!(
                tokio::time::Instant::now() < deadline,
                "TCC failed connection remained active before source close"
            );
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
        source.verify_tcc_binding(false).await.unwrap();
        source.close().await.unwrap();
    }
    let cancelled_connection = seen[0];
    let timed_out_connection = seen[1];
    assert_ne!(cancelled_connection, timed_out_connection);
    save(
        "binding-retirement.json",
        serde_json::json!({"cancelled_connection":cancelled_connection,"timed_out_connection":timed_out_connection,"post_failure_check_passed":true,"remaining_failed_sessions":0}),
    );
}
