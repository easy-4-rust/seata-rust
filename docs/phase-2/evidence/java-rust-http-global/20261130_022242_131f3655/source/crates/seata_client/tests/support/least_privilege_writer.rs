//! 受限 X509 写入身份的原生 CRUD 与不可见约束拒绝，不以管理员代替业务执行。
use rbatis::executor::Executor;
use seata_db_mysql::{DbError, MySqlDataSource};
use seata_orm_rbatis::RbatisMySqlExecutor;
use sqlx::MySqlConnection;
use std::path::Path;

pub async fn verify(source: &MySqlDataSource, admin: &mut MySqlConnection, out: &Path) {
    let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let mut affected = Vec::new();
    for (sql, values) in [
        (
            "INSERT INTO rm_host_records(id,v) VALUES(?,?)",
            vec![rbs::Value::I32(2), rbs::Value::I32(20)],
        ),
        (
            "UPDATE rm_host_records SET v=? WHERE id=?",
            vec![rbs::Value::I32(21), rbs::Value::I32(2)],
        ),
    ] {
        affected.push(executor.exec(sql, values).await.unwrap().rows_affected);
    }
    let rows: Vec<serde_json::Value> = rbatis::decode::decode(
        executor
            .query("SELECT id,v FROM rm_host_records ORDER BY id", vec![])
            .await
            .unwrap(),
    )
    .unwrap();
    assert_eq!(
        rows,
        vec![
            serde_json::json!({"id":1,"v":10}),
            serde_json::json!({"id":2,"v":21})
        ]
    );
    affected.push(
        executor
            .exec(
                "DELETE FROM rm_host_records WHERE id=?",
                vec![rbs::Value::I32(2)],
            )
            .await
            .unwrap()
            .rows_affected,
    );
    assert_eq!(affected, vec![1, 1, 1]);
    let independent: (i64, i64) =
        sqlx::query_as("SELECT COUNT(*),CAST(SUM(v) AS SIGNED) FROM rm_host_records")
            .fetch_one(&mut *admin)
            .await
            .unwrap();
    assert_eq!(independent, (1, 10));
    executor.into_transaction().rollback().await.unwrap();
    sqlx::raw_sql("CREATE TABLE lp_trigger_effect(v INT) ENGINE=InnoDB; CREATE TRIGGER lp_hidden_trigger AFTER UPDATE ON rm_host_records FOR EACH ROW INSERT INTO lp_trigger_effect VALUES(NEW.v)").execute(&mut *admin).await.unwrap();
    let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let error = executor
        .exec(
            "UPDATE rm_host_records SET v=? WHERE id=?",
            vec![rbs::Value::I32(12), rbs::Value::I32(1)],
        )
        .await
        .unwrap_err();
    assert_eq!(error.to_string(), "rbatis MySQL AT transaction failed");
    executor.into_transaction().rollback().await.unwrap();
    core_rejection(
        source,
        "UPDATE rm_host_records SET v=12 WHERE id=1",
        "table trigger",
    )
    .await;
    let effects: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM lp_trigger_effect")
        .fetch_one(&mut *admin)
        .await
        .unwrap();
    assert_eq!(effects, 0);
    sqlx::raw_sql("DROP TRIGGER lp_hidden_trigger; DROP TABLE lp_trigger_effect; CREATE DATABASE IF NOT EXISTS lp_foreign; CREATE TABLE lp_foreign.child(id INT PRIMARY KEY,parent INT,FOREIGN KEY(parent) REFERENCES admission.rm_host_records(id) ON DELETE CASCADE) ENGINE=InnoDB; INSERT INTO lp_foreign.child VALUES(1,1)").execute(&mut *admin).await.unwrap();
    let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let error = executor
        .exec(
            "DELETE FROM rm_host_records WHERE id=?",
            vec![rbs::Value::I32(1)],
        )
        .await
        .unwrap_err();
    assert_eq!(error.to_string(), "rbatis MySQL AT transaction failed");
    executor.into_transaction().rollback().await.unwrap();
    core_rejection(
        source,
        "DELETE FROM rm_host_records WHERE id=1",
        "inbound/outbound foreign key",
    )
    .await;
    let child: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM lp_foreign.child")
        .fetch_one(&mut *admin)
        .await
        .unwrap();
    assert_eq!(child, 1);
    sqlx::query("DROP TABLE lp_foreign.child")
        .execute(&mut *admin)
        .await
        .unwrap();
    let final_rows: (i64, i64) =
        sqlx::query_as("SELECT COUNT(*),CAST(SUM(v) AS SIGNED) FROM rm_host_records")
            .fetch_one(&mut *admin)
            .await
            .unwrap();
    assert_eq!(final_rows, (1, 10));
    std::fs::write(out.join("producer-privileges.json"),serde_json::to_vec_pretty(&serde_json::json!({"affected":affected,"read_own_rows":rows,"independent_before_rollback":independent,"final_rows":final_rows,"hidden_trigger_rejected":true,"trigger_effects":effects,"cross_schema_inbound_fk_rejected":true,"child_rows_preserved":child})).unwrap()).unwrap();
}

async fn core_rejection(source: &MySqlDataSource, sql: &str, expected: &str) {
    // ORM 显示按既有契约脱敏；另用同一身份正式事务的类型错误确认真实准入原因。
    let mut local = source.begin().await.unwrap();
    let sql = seata_at::SqlRecognizerFactory::recognize(sql).unwrap();
    let error = local.execute_with_result(&sql, &[]).await.unwrap_err();
    assert!(matches!(error, DbError::Unsupported { feature } if feature == expected));
    local.rollback().await.unwrap();
}
