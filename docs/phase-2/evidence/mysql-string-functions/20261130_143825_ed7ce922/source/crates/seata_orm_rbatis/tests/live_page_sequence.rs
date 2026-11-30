//! 原生分页重叠、标记身份及未轮询参数的真实 MySQL 验收。
// 上游分页宏生成 pub 函数，不接收 doc 属性；只豁免此现场测试。
#![allow(clippy::unwrap_used, clippy::expect_used, missing_docs)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
use rbatis::executor::{Executor, RBatisRef};
use seata_orm_rbatis::{RbatisMySqlExecutor, RbatisMySqlPageExecutor};
use std::time::Duration;

/// 真实单表分页的最小原生模型，无额外连接或提交能力。
#[derive(Debug, serde::Deserialize, serde::Serialize)]
struct PageRow {
    id: u64,
    note: String,
}
rbatis::pysql_select_page!(sequence_page() -> PageRow =>
    "`select id,note from orm_page_sequence order by id`"
);

fn record(name: &str, value: serde_json::Value) {
    if let Some(folder) = std::env::var_os("SEATA_RBATIS_PAGE_SEQUENCE_OUT") {
        let folder = std::path::PathBuf::from(folder);
        std::fs::create_dir_all(&folder).unwrap();
        std::fs::write(
            folder.join(name),
            serde_json::to_vec_pretty(&value).unwrap(),
        )
        .unwrap();
    }
}

#[tokio::test]
#[ignore = "requires independently owned MySQL and root processlist observation"]
async fn overlapping_pages_cannot_revive_a_rejected_sequence() {
    let mut admin = owned_mysql::admin().await;
    let mut observer = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE orm_page_sequence(id BIGINT UNSIGNED PRIMARY KEY,note VARCHAR(30) NOT NULL) ENGINE=InnoDB; INSERT INTO orm_page_sequence VALUES(1,'one'),(2,'two')")
        .execute(&mut admin).await.unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let original_id = executor.id();
    let page = RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 1)).unwrap();
    sqlx::raw_sql("LOCK TABLES orm_page_sequence WRITE")
        .execute(&mut admin)
        .await
        .unwrap();
    let waiting;
    {
        let first = sequence_page(&page, page.page_request());
        tokio::pin!(first);
        // 持续驱动原查询，直到独立 MySQL 观察者证明它确实在等待真实元数据锁。
        let observe = tokio::time::timeout(Duration::from_secs(5), async {
            loop {
                let count: (i64,) = sqlx::query_as("SELECT COUNT(*) FROM information_schema.PROCESSLIST WHERE DB=DATABASE() AND STATE='Waiting for table metadata lock' AND INFO LIKE '%orm_page_sequence%'")
                    .fetch_one(&mut observer).await.unwrap();
                if count.0 > 0 {
                    break count.0;
                }
                tokio::time::sleep(Duration::from_millis(10)).await;
            }
        });
        waiting = tokio::select! {
            result = &mut first => panic!("first page escaped the real lock barrier: {result:?}"),
            result = observe => result.expect("first page must reach the observed MySQL lock barrier"),
        };
        let second = tokio::time::timeout(
            Duration::from_secs(1),
            sequence_page(&page, page.page_request()),
        )
        .await
        .expect("overlapping page must be rejected without waiting for the database");
        assert!(second.is_err(), "overlapping native page was accepted");
        assert!(second.unwrap_err().to_string().contains("overlap or reuse"));
        sqlx::raw_sql("UNLOCK TABLES")
            .execute(&mut admin)
            .await
            .unwrap();
        let first_result = first.await;
        assert!(
            first_result.is_err(),
            "completed count revived a rejected pagination sequence"
        );
        assert!(first_result
            .unwrap_err()
            .to_string()
            .contains("sequence invalidated"));
    }
    assert!(sequence_page(&page, page.page_request()).await.is_err());
    let executor = page.into_executor();
    assert_eq!(executor.id(), original_id);
    let rows = executor
        .query("SELECT id,note FROM orm_page_sequence ORDER BY id", vec![])
        .await
        .unwrap();
    assert_eq!(rows.as_array().unwrap().len(), 2);
    executor.into_transaction().rollback().await.unwrap();
    source.close().await.unwrap();
    let physical: (i64,) = sqlx::query_as("SELECT COUNT(*) FROM orm_page_sequence")
        .fetch_one(&mut observer)
        .await
        .unwrap();
    assert_eq!(physical.0, 2);
    record(
        "overlap.json",
        serde_json::json!({"pid":std::process::id(),"mysql_waiters":waiting,"second_rejected_before_unlock":true,"first_rejected_after_unlock":true,"sequence_stays_rejected":true,"original_transaction_usable":true,"executor_id":original_id,"physical_rows":2}),
    );
}

#[tokio::test]
#[ignore = "requires independently owned MySQL"]
async fn forged_markers_and_deep_unpolled_values_are_rejected() {
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let mut observations = Vec::new();
    for mode in ["wrong_request", "both_markers", "deep_unpolled"] {
        let executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
        let page = RbatisMySqlPageExecutor::new(
            executor,
            rbatis::PageRequest::new(1, 1).set_do_count(false),
        )
        .unwrap();
        let plugin = page
            .rb_ref()
            .get_intercept::<rbatis::plugin::intercept_page::PageIntercept>()
            .unwrap();
        let mut request = page.page_request().clone();
        if mode == "wrong_request" {
            request.page_size = 1025;
        }
        plugin.select_ids.insert(page.id(), request.clone());
        if mode == "both_markers" {
            plugin.count_ids.insert(page.id(), request);
        }
        let mut values = Vec::new();
        let sql = if mode == "deep_unpolled" {
            let mut value = rbs::Value::Null;
            for _ in 0..40_000 {
                value = rbs::Value::Array(vec![value]);
            }
            values.push(value);
            "select id,note from orm_page_sequence where id=?"
        } else {
            "select id,note from orm_page_sequence"
        };
        let future = page.query(sql, values);
        if mode == "deep_unpolled" {
            drop(future);
        } else {
            assert!(
                future.await.is_err(),
                "forged pagination marker was accepted"
            );
        }
        assert!(plugin.select_ids.is_empty() && plugin.count_ids.is_empty());
        assert!(sequence_page(&page, page.page_request()).await.is_err());
        page.into_executor()
            .into_transaction()
            .rollback()
            .await
            .unwrap();
        observations.push(mode);
    }
    source.close().await.unwrap();
    record(
        "markers.json",
        serde_json::json!({"pid":std::process::id(),"rejected":observations,"deep_unpolled_depth":40000,"original_transactions_rolled_back":3}),
    );
}
