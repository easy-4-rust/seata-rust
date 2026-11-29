//! 原生 insert_many 的生成键、分块与失败回滚。
#[path = "batch_observer.rs"]
mod batch_observer;
use crate::entity_cases::{ActiveModel, Column, Entity};
use batch_observer::BatchObserver;
use sea_orm::{
    ActiveValue::{NotSet, Set},
    EntityTrait, QueryOrder,
};
use seata_db_mysql::{DbError, MySqlDataSource};
use seata_orm_seaorm::{SeaOrmMySqlConnection, SeaOrmMySqlStatement};
use std::fmt::Write;
use std::path::Path;
pub fn models(id: &str) -> Vec<ActiveModel> {
    let amounts = [
        "9007199254740993.1250",
        "-9007199254740993.0001",
        "0.1000",
        "123.4500",
        "1.0000",
        "2.0000",
    ];
    let notes = [
        Some("first ?"),
        Some("第二行 ?"),
        None,
        Some("four"),
        None,
        Some("six"),
    ];
    let values = [Some(21), None, Some(23), Some(24), None, Some(26)];
    let payloads = [
        serde_json::json!({"n":9007199254740993_u64,"s":"中文"}),
        serde_json::Value::Null,
        serde_json::json!({"u":u64::MAX}),
        serde_json::json!({"i":4}),
        serde_json::json!({"i":5}),
        serde_json::json!({"i":6}),
    ];
    (0..if id == "batch_chunked" { 6 } else { 3 })
        .map(|i| ActiveModel {
            id: if matches!(id, "batch_mixed" | "batch_sparse") && i == 1 {
                Set(1000)
            } else {
                NotSet
            },
            v: if id == "batch_sparse" && i == 0 {
                NotSet
            } else {
                Set(values[i])
            },
            note: if id == "batch_sparse" && i == 0 {
                NotSet
            } else {
                Set(notes[i].map(str::to_owned))
            },
            amount: Set(amounts[i].parse().unwrap()),
            bytes: Set(vec![0, 255, 0, (i + 1) as u8]),
            payload: Set(payloads[i].clone()),
        })
        .collect()
}
pub fn plans(id: &str) -> Vec<SeaOrmMySqlStatement> {
    let models = models(id);
    models
        .chunks(if id == "batch_chunked" {
            2
        } else {
            models.len()
        })
        .map(|part| SeaOrmMySqlStatement::from_query(&Entity::insert_many(part.to_vec())).unwrap())
        .collect()
}
pub async fn apply(id: &str, connection: &SeaOrmMySqlConnection<'_>) -> (u64, serde_json::Value) {
    let observed = BatchObserver::new(connection);
    let models = models(id);
    let mut returned = Vec::new();
    let mut count_returned = None;
    for part in models.chunks(if id == "batch_chunked" {
        2
    } else {
        models.len()
    }) {
        if id == "batch_sparse" {
            count_returned = Some(
                Entity::insert_many(part.to_vec())
                    .exec_without_returning(&observed)
                    .await
                    .unwrap(),
            );
        } else {
            returned.push(
                Entity::insert_many(part.to_vec())
                    .exec(&observed)
                    .await
                    .unwrap()
                    .last_insert_id,
            );
        }
    }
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
    }
    if id != "batch_sparse" {
        assert_eq!(returned, ids);
    } else {
        assert_eq!(count_returned, Some(3));
    }
    let models = Entity::find()
        .order_by_asc(Column::Id)
        .all(connection)
        .await
        .unwrap();
    let rows = models
        .iter()
        .map(|m| {
            serde_json::json!([
                m.id.to_string(),
                m.v,
                m.note,
                m.amount.to_string(),
                m.bytes.iter().fold(String::new(), |mut text, b| {
                    write!(&mut text, "{b:02X}").unwrap();
                    text
                }),
                m.payload
            ])
        })
        .collect::<Vec<_>>();
    let affected = calls
        .iter()
        .map(|c| c["rows"].as_u64().unwrap())
        .sum::<u64>();
    (
        affected,
        serde_json::json!({"read_own_ids":models.iter().map(|m|m.id).collect::<Vec<_>>(),"native_count":models.len(),"model_rows":rows,
        "native_returned_id":returned.last(),"returned_ids":returned,"count_returned":count_returned,"statement_receipts":calls,
        "native_api":if id=="batch_sparse"{"seaorm_insert_many_exec_without_returning"}else{"seaorm_insert_many_exec"}}),
    )
}
pub async fn setup(admin: &mut sqlx::MySqlConnection) {
    sqlx::raw_sql("DROP TABLE IF EXISTS orm_items; CREATE TABLE orm_items(id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,v INT NULL,note VARCHAR(64) NULL,amount DECIMAL(24,4) NOT NULL,bytes VARBINARY(16) NOT NULL,payload JSON NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=100; INSERT INTO orm_items VALUES(1,12,'one',12.3400,X'0100FF','{\"a\":1}'),(2,NULL,NULL,0.0000,X'','null')").execute(admin).await.unwrap();
}
pub async fn failure(source: &MySqlDataSource, admin: &mut sqlx::MySqlConnection, out: &Path) {
    setup(admin).await;
    sqlx::query("UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_statements_history_long'").execute(&mut *admin).await.unwrap();
    sqlx::query("TRUNCATE TABLE performance_schema.events_statements_history_long")
        .execute(&mut *admin)
        .await
        .unwrap();
    let mut local = source.begin().await.unwrap();
    let calls = {
        let connection = SeaOrmMySqlConnection::new(&mut local);
        let observed = BatchObserver::new(&connection);
        let mut models = models("batch_chunked");
        models.truncate(4);
        models[2].id = Set(2);
        Entity::insert_many(models[..2].to_vec())
            .exec(&observed)
            .await
            .unwrap();
        assert!(Entity::insert_many(models[2..].to_vec())
            .exec(&observed)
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
