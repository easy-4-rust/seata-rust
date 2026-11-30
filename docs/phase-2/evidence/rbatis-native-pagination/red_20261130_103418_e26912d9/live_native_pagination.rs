//! 原生分页宏必须使用原 AT 事务；由独立自有 MySQL 运行器执行。
#![allow(clippy::unwrap_used)]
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

#[tokio::test]
#[ignore = "requires independently owned MySQL; native pagination acceptance is not yet implemented"]
async fn native_page_macro_uses_original_at_transaction() {
    let mut admin = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE orm_page_items(id BIGINT UNSIGNED PRIMARY KEY,note VARCHAR(30) NOT NULL) ENGINE=InnoDB; INSERT INTO orm_page_items VALUES(1,'one'),(2,'two'),(3,'three')")
        .execute(&mut admin).await.unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None))
        .await.unwrap();
    let executor = seata_orm_rbatis::RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let result = native_page(&executor, &rbatis::PageRequest::new(2, 1)).await;
    // 先释放原事务与连接，使红色验收也不遗留事务或元数据锁。
    executor.into_transaction().rollback().await.unwrap();
    source.close().await.unwrap();
    let page = result.expect("native pagination must execute on the original AT transaction");
    assert_eq!(page.total, 3);
    assert_eq!(page.records.len(), 1);
    assert_eq!(page.records[0].id, 2);
    assert_eq!(page.records[0].note, "two");
}
