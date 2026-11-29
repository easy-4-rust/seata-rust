//! 真实 rbatis 批量、分块回执与失败后原事务回滚。
#[path = "batch_capture.rs"]
mod batch_capture;
#[path = "batch_item.rs"]
mod batch_item;
#[path = "batch_observer.rs"]
mod batch_observer;
use batch_item::BatchItem;
pub use batch_observer::BatchObserver;
use seata_db_mysql::{DbError, MySqlDataSource};
use seata_orm_rbatis::RbatisMySqlExecutor;
use std::fmt::Write;
use std::path::Path;

pub async fn plans(id: &str) -> Vec<seata_orm_rbatis::RbatisMySqlStatement> {
    let capture = batch_capture::BatchCapture::new();
    write(id, &capture).await;
    capture.into_plans()
}
pub async fn write(
    id: &str,
    executor: &dyn rbatis::executor::Executor,
) -> rbatis::rbdc::db::ExecResult {
    batch_item::write(id, executor).await.unwrap()
}
pub async fn apply(id: &str, observed: &BatchObserver) -> (u64, serde_json::Value) {
    let result = write(id, observed).await;
    let calls = observed.calls();
    let ids = if id == "batch_chunked" {
        vec![101, 115, 129]
    } else {
        vec![101]
    };
    assert_eq!(calls.len(), ids.len());
    for (call, expected) in calls.iter().zip(&ids) {
        assert_eq!(
            call["last_insert_id"],
            serde_json::json!(expected),
            "original batch statement receipt"
        );
        assert_eq!(call["ok"], true);
        assert!(!call["sql"].as_str().unwrap().contains("中文"));
    }
    let affected = if id == "batch_chunked" { 6 } else { 3 };
    assert_eq!(result.rows_affected, affected);
    assert_eq!(result.last_insert_id.as_u64(), ids.last().copied());
    let mut models = BatchItem::select_by_map(observed, rbs::value! {})
        .await
        .unwrap();
    models.sort_by_key(|m| m.id.unwrap());
    let rows = models
        .iter()
        .map(|m| {
            serde_json::json!([
                m.id.unwrap().to_string(),
                m.v,
                m.note,
                m.amount.to_string(),
                m.bytes.0.iter().fold(String::new(), |mut text, b| {
                    write!(&mut text, "{b:02X}").unwrap();
                    text
                }),
                serde_json::from_str::<serde_json::Value>(&m.payload).unwrap()
            ])
        })
        .collect::<Vec<_>>();
    (
        affected,
        serde_json::json!({"read_own_ids":models.iter().map(|m|m.id.unwrap()).collect::<Vec<_>>(),"native_count":models.len(),
        "model_rows":rows,"native_returned_id":result.last_insert_id.as_u64(),"statement_receipts":calls,"native_api":"rbatis_insert_batch"}),
    )
}
pub async fn setup(admin: &mut sqlx::MySqlConnection) {
    sqlx::raw_sql("DROP TABLE IF EXISTS orm_items; CREATE TABLE orm_items(id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,v INT NULL,note VARCHAR(64) NULL,amount DECIMAL(24,4) NOT NULL,bytes VARBINARY(16) NOT NULL,payload JSON NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=100; INSERT INTO orm_items VALUES(1,12,'one',12.3400,X'0100FF','{\"a\":1}'),(2,NULL,NULL,0.0000,X'','null')")
        .execute(admin).await.unwrap();
}
pub async fn failure(source: &MySqlDataSource, admin: &mut sqlx::MySqlConnection, out: &Path) {
    setup(admin).await;
    sqlx::query("UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_statements_history_long'").execute(&mut *admin).await.unwrap();
    sqlx::query("TRUNCATE TABLE performance_schema.events_statements_history_long")
        .execute(&mut *admin)
        .await
        .unwrap();
    let observed = BatchObserver::new(RbatisMySqlExecutor::new(source.begin().await.unwrap()));
    let calls = {
        let mut models = batch_item::models("batch_chunked");
        models.truncate(4);
        models[2].id = Some(2);
        assert!(BatchItem::insert_batch(&observed, &models, 2)
            .await
            .is_err());
        observed.calls()
    };
    assert_eq!(calls.len(), 2);
    assert_eq!(calls[0]["rows"], 2);
    assert_eq!(calls[1]["ok"], false);
    let invisible: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM orm_items")
        .fetch_one(&mut *admin)
        .await
        .unwrap();
    assert_eq!(invisible, 2);
    let mut local = observed.into_inner().into_transaction();
    assert!(matches!(
        local
            .execute_with_result(
                &seata_at::SqlRecognizerFactory::recognize("UPDATE orm_items SET v=0 WHERE id=1")
                    .unwrap(),
                &[]
            )
            .await,
        Err(DbError::Poisoned)
    ));
    local.rollback().await.unwrap();
    let ids: Vec<u64> = sqlx::query_scalar("SELECT id FROM orm_items ORDER BY id")
        .fetch_all(&mut *admin)
        .await
        .unwrap();
    assert_eq!(ids, vec![1, 2]);
    let errors:Vec<String>=sqlx::query_scalar("SELECT CAST(JSON_ARRAY(MYSQL_ERRNO,RETURNED_SQLSTATE,ROWS_AFFECTED) AS CHAR) FROM performance_schema.events_statements_history_long WHERE MYSQL_ERRNO=1062").fetch_all(&mut *admin).await.unwrap();
    std::fs::write(
        out.join("mysql-duplicate-errors.json"),
        serde_json::to_vec_pretty(&errors).unwrap(),
    )
    .unwrap();
    assert!(!errors.is_empty(), "actual duplicate-key error missing");
    std::fs::write(out.join("batch-failure.json"),serde_json::to_vec_pretty(&serde_json::json!({"calls":calls,"mysql_errors":errors.iter().map(|r|serde_json::from_str::<serde_json::Value>(r).unwrap()).collect::<Vec<_>>(),"uncommitted_visible_rows":invisible,"after_rollback_ids":ids,"poisoned":true})).unwrap()).unwrap();
}
