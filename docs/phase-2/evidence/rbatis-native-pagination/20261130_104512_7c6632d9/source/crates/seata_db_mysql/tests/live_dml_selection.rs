//! 原 MySQL 限行选中主键、镜像顺序、绑定/元数据拒绝与本地回滚。
#![allow(clippy::unwrap_used, clippy::expect_used, dead_code)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
use seata_at::SqlRecognizerFactory;
use seata_datasource::{FieldValue, TableRecords};
use seata_db_mysql::MySqlDataSource;

fn keys(records: &TableRecords) -> Vec<Vec<i64>> {
    records
        .rows()
        .iter()
        .map(|row| {
            row.primary_keys()
                .map(|field| match field.value() {
                    FieldValue::Signed(v) => *v,
                    _ => panic!("integer fixture PK"),
                })
                .collect()
        })
        .collect()
}

#[tokio::test]
#[ignore = "requires owned MySQL; native_dml_selection_component.py"]
async fn ordered_selection_keeps_actual_rows_and_image_identity_order() {
    let out = std::path::PathBuf::from(std::env::var("SEATA_DML_SELECTION_OUT").unwrap());
    let mut admin = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE dml_keywords(id INT PRIMARY KEY,`order` INT NOT NULL,`limit` INT NOT NULL) ENGINE=InnoDB; INSERT INTO dml_keywords VALUES(1,10,0),(2,10,0)").execute(&mut admin).await.unwrap();
    sqlx::raw_sql("CREATE TABLE dml_records(id INT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB; INSERT INTO dml_records VALUES(1,10),(2,10),(3,20),(4,30); CREATE TABLE dml_composite(tenant INT,id INT,v INT NOT NULL,PRIMARY KEY(tenant,id)) ENGINE=InnoDB; INSERT INTO dml_composite VALUES(1,1,10),(1,2,10),(2,1,20),(2,2,20)").execute(&mut admin).await.unwrap();
    let source = MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let mut observations = Vec::new();
    for (sql, parameters, expected) in [
        (
            "UPDATE dml_records SET v=-v WHERE v>=? ORDER BY v DESC,id DESC LIMIT ?",
            vec![FieldValue::Signed(10), FieldValue::Unsigned(2)],
            vec![vec![4], vec![3]],
        ),
        (
            "UPDATE dml_records SET v=? WHERE v=? ORDER BY id DESC LIMIT ?",
            vec![
                FieldValue::Signed(99),
                FieldValue::Signed(10),
                FieldValue::Signed(1),
            ],
            vec![vec![2]],
        ),
        (
            "DELETE FROM dml_records WHERE v=? ORDER BY v,id DESC LIMIT 2",
            vec![FieldValue::Signed(10)],
            vec![vec![2], vec![1]],
        ),
        (
            "DELETE FROM dml_records AS d ORDER BY d.id DESC LIMIT 1",
            vec![],
            vec![vec![4]],
        ),
        (
            "UPDATE dml_records SET v=v+1 ORDER BY id DESC",
            vec![],
            vec![vec![4], vec![3], vec![2], vec![1]],
        ),
        (
            "UPDATE dml_composite SET v=v+1 ORDER BY v DESC,tenant DESC,id DESC LIMIT 3",
            vec![],
            vec![vec![2, 2], vec![2, 1], vec![1, 2]],
        ),
        (
            "UPDATE dml_keywords a SET a.limit=? WHERE a.order=? ORDER BY a.id DESC LIMIT ?",
            vec![
                FieldValue::Signed(7),
                FieldValue::Signed(10),
                FieldValue::Unsigned(1),
            ],
            vec![vec![2]],
        ),
    ] {
        let plan = SqlRecognizerFactory::recognize(sql).unwrap();
        let mut local = source.begin().await.unwrap();
        let affected = local.execute(&plan, &parameters).await.unwrap();
        assert_eq!(affected, expected.len() as u64);
        let log = &local.undo_logs()[0];
        assert_eq!(keys(log.before_image()), expected);
        if sql.starts_with("UPDATE") {
            assert_eq!(keys(log.after_image()), expected);
        } else {
            assert!(log.after_image().rows().is_empty());
        }
        observations.push(serde_json::json!({"sql":sql,"affected":affected,"before_keys":keys(log.before_image()),"after_keys":keys(log.after_image())}));
        local.rollback().await.unwrap();
    }
    for sql in [
        "UPDATE dml_records SET v=v+1 ORDER BY id LIMIT 0",
        "DELETE FROM dml_records WHERE id>9 ORDER BY id LIMIT 2",
    ] {
        let mut local = source.begin().await.unwrap();
        assert_eq!(
            local
                .execute(&SqlRecognizerFactory::recognize(sql).unwrap(), &[])
                .await
                .unwrap(),
            0
        );
        assert!(local.undo_logs().is_empty());
        local.rollback().await.unwrap();
    }
    for (sql, params) in [
        ("UPDATE dml_records SET v=v+1 ORDER BY v LIMIT 2", vec![]),
        ("DELETE FROM dml_composite ORDER BY tenant LIMIT 1", vec![]),
        (
            "DELETE FROM dml_records ORDER BY missing,id LIMIT 1",
            vec![],
        ),
        (
            "DELETE FROM dml_records ORDER BY id LIMIT ?",
            vec![FieldValue::Text("2".into())],
        ),
        (
            "DELETE FROM dml_records ORDER BY id LIMIT ?",
            vec![FieldValue::Signed(-1)],
        ),
        (
            "DELETE FROM dml_records ORDER BY id LIMIT ?",
            vec![FieldValue::Unsigned(1025)],
        ),
    ] {
        let mut local = source.begin().await.unwrap();
        assert!(
            local
                .execute(&SqlRecognizerFactory::recognize(sql).unwrap(), &params)
                .await
                .is_err(),
            "{sql}"
        );
        assert!(local.undo_logs().is_empty());
        local.rollback().await.unwrap();
    }
    let rows: Vec<(i32, i32)> = sqlx::query_as("SELECT id,v FROM dml_records ORDER BY id")
        .fetch_all(&mut admin)
        .await
        .unwrap();
    assert_eq!(rows, vec![(1, 10), (2, 10), (3, 20), (4, 30)]);
    let composite: Vec<(i32, i32, i32)> =
        sqlx::query_as("SELECT tenant,id,v FROM dml_composite ORDER BY tenant,id")
            .fetch_all(&mut admin)
            .await
            .unwrap();
    assert_eq!(
        composite,
        vec![(1, 1, 10), (1, 2, 10), (2, 1, 20), (2, 2, 20)]
    );
    let keywords: Vec<(i32, i32, i32)> =
        sqlx::query_as("SELECT id,`order`,`limit` FROM dml_keywords ORDER BY id")
            .fetch_all(&mut admin)
            .await
            .unwrap();
    assert_eq!(keywords, vec![(1, 10, 0), (2, 10, 0)]);
    std::fs::write(out.join("observations.json"),serde_json::to_vec_pretty(&serde_json::json!({"cases":observations,"zero_match_cases":2,"rejected_cases":6,"final_rows":rows,"final_composite":composite,"final_keywords":keywords,"persisted_undo":false,"tc_globals":0})).unwrap()).unwrap();
    source.close().await.unwrap();
}
