//! 原生分页宏必须使用原 AT 事务；由独立自有 MySQL 运行器执行。
// 原生分页宏生成 pub 函数，宏不提供传入 doc 属性的入口；仅此现场测试豁免。
#![allow(clippy::unwrap_used, clippy::expect_used, missing_docs)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;

#[derive(Debug, serde::Deserialize, serde::Serialize)]
struct PageItem {
    id: u64,
    note: String,
}

rbatis::pysql_select_page!(native_page() -> PageItem =>
    "`select id,note from orm_page_items order by id`"
);
rbatis::pysql_select_page!(empty_page(minimum: u64) -> PageItem =>
    "`select id,note from orm_page_items where id > #{minimum} order by id`"
);

#[tokio::test]
#[ignore = "requires independently owned MySQL; native pagination acceptance runner"]
async fn native_page_macro_uses_original_at_transaction() {
    let mut admin = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE orm_page_items(id BIGINT UNSIGNED PRIMARY KEY,note VARCHAR(30) NOT NULL) ENGINE=InnoDB; INSERT INTO orm_page_items VALUES(1,'one'),(2,'two'),(3,'three')")
        .execute(&mut admin).await.unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let pagination =
        seata_orm_rbatis::RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(2, 1))
            .unwrap();
    let result = native_page(&pagination, pagination.page_request()).await;
    let page = result.expect("native pagination must execute on the original AT transaction");
    assert_eq!(page.total, 3);
    assert_eq!(page.records.len(), 1);
    assert_eq!(page.records[0].id, 2);
    assert_eq!(page.records[0].note, "two");
    assert!(native_page(&pagination, pagination.page_request())
        .await
        .is_err());
    let executor = pagination.into_executor();
    sqlx::query("INSERT INTO orm_page_items VALUES(4,'external')")
        .execute(&mut admin)
        .await
        .unwrap();
    let pagination =
        seata_orm_rbatis::RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 10))
            .unwrap();
    let page = native_page(&pagination, pagination.page_request())
        .await
        .unwrap();
    assert_eq!(page.total, 3);
    assert_eq!(
        page.records.iter().map(|r| r.id).collect::<Vec<_>>(),
        [1, 2, 3]
    );
    let executor = pagination.into_executor();
    let pagination = seata_orm_rbatis::RbatisMySqlPageExecutor::new(
        executor,
        rbatis::PageRequest::new(2, 1).set_do_count(false),
    )
    .unwrap();
    let page = native_page(&pagination, pagination.page_request())
        .await
        .unwrap();
    assert_eq!(page.total, 0);
    assert_eq!(page.records[0].id, 2);
    let executor = pagination.into_executor();
    let pagination =
        seata_orm_rbatis::RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 10))
            .unwrap();
    let page = empty_page(&pagination, pagination.page_request(), 50)
        .await
        .unwrap();
    assert_eq!(page.total, 0);
    assert!(page.records.is_empty());
    pagination
        .into_executor()
        .into_transaction()
        .rollback()
        .await
        .unwrap();
    for request in [
        rbatis::PageRequest::new(1, 0),
        rbatis::PageRequest::new(1, 1025),
        rbatis::PageRequest::new(u64::MAX, 1024),
        rbatis::PageRequest::new(1_000_002, 1),
    ] {
        let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
        assert!(seata_orm_rbatis::RbatisMySqlPageExecutor::new(executor, request).is_err());
    }
    use rbatis::executor::{Executor, RBatisRef};
    let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let pagination =
        seata_orm_rbatis::RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 1))
            .unwrap();
    pagination.rb_ref().intercepts.push(std::sync::Arc::new(
        rbatis::plugin::intercept_page::PageIntercept::new(),
    ));
    assert!(native_page(&pagination, pagination.page_request())
        .await
        .is_err());
    pagination
        .into_executor()
        .into_transaction()
        .rollback()
        .await
        .unwrap();
    let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let pagination =
        seata_orm_rbatis::RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 1))
            .unwrap();
    assert!(pagination
        .exec("DELETE FROM orm_page_items", vec![])
        .await
        .is_err());
    assert!(native_page(&pagination, pagination.page_request())
        .await
        .is_err());
    pagination
        .into_executor()
        .into_transaction()
        .rollback()
        .await
        .unwrap();
    let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let pagination = seata_orm_rbatis::RbatisMySqlPageExecutor::new(
        executor,
        rbatis::PageRequest::new(1, 1).set_do_count(false),
    )
    .unwrap();
    let plugin = pagination
        .rb_ref()
        .get_intercept::<rbatis::plugin::intercept_page::PageIntercept>()
        .unwrap();
    plugin
        .select_ids
        .insert(pagination.id(), pagination.page_request().clone());
    drop(pagination.query("select id,note from orm_page_items order by id", vec![]));
    assert!(native_page(&pagination, pagination.page_request())
        .await
        .is_err());
    pagination
        .into_executor()
        .into_transaction()
        .rollback()
        .await
        .unwrap();
    sqlx::raw_sql("LOCK TABLES orm_page_items WRITE")
        .execute(&mut admin)
        .await
        .unwrap();
    let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let pagination = seata_orm_rbatis::RbatisMySqlPageExecutor::new(
        executor,
        rbatis::PageRequest::new(1, 1).set_do_count(false),
    )
    .unwrap();
    assert!(tokio::time::timeout(
        std::time::Duration::from_millis(100),
        native_page(&pagination, pagination.page_request())
    )
    .await
    .is_err());
    sqlx::raw_sql("UNLOCK TABLES")
        .execute(&mut admin)
        .await
        .unwrap();
    assert!(native_page(&pagination, pagination.page_request())
        .await
        .is_err());
    assert!(pagination
        .into_executor()
        .into_transaction()
        .rollback()
        .await
        .is_err());
    source.close().await.unwrap();
    let count: (i64,) = sqlx::query_as("SELECT COUNT(*) FROM orm_page_items")
        .fetch_one(&mut admin)
        .await
        .unwrap();
    assert_eq!(count.0, 4);
}
