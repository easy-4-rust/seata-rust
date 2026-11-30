//! 原生 HTML 自动分页与手写 COUNT/分页模板必须复用同一个真实 AT 事务。
// 上游宏生成 pub 函数，不能传入 doc 属性；只豁免此现场测试。
#![allow(clippy::unwrap_used, clippy::expect_used, missing_docs)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
use rbatis::executor::Executor;
use seata_orm_rbatis::{RbatisMySqlExecutor, RbatisMySqlPageExecutor};

/// 保留 NULL 与原生 u64 的分页行；对应 Java: 无直接对象，Rust 测试模型。
#[derive(Debug, serde::Deserialize, serde::Serialize)]
struct PageRow {
    id: u64,
    note: Option<String>,
}

#[rbatis::html_sql(
    r#"<select id="auto_html_page">
    `select id,note from orm_html_pages`
    <if test="minimum > 0">` where id >= #{minimum}`</if>
    ` order by id`
</select>"#
)]
async fn auto_html_page(
    executor: &dyn Executor,
    page_req: &rbatis::PageRequest,
    minimum: u64,
) -> Result<rbatis::Page<PageRow>, rbatis::Error> {
    rbatis::impled!()
}
rbatis::htmlsql_select_page!(manual_html_page(minimum: u64) -> PageRow => r#"
<select id="manual_html_page">
  <if test="do_count == true">`select count(1) from orm_html_pages where id >= #{minimum}`</if>
  <if test="do_count == false">`select id,note from orm_html_pages where id >= #{minimum} order by id limit #{page_no},#{page_size}`</if>
</select>"#);
rbatis::pysql_select_page!(manual_python_page(minimum: u64) -> PageRow =>
    r#"`select `
if do_count == true:
    `count(1)`
if do_count == false:
    `id,note`
` from orm_html_pages where id >= #{minimum}`
if do_count == false:
    ` order by id limit #{page_no},#{page_size}`"#
);
rbatis::pysql_select_page!(literal_python_page() -> PageRow =>
    "`select id,note from orm_html_pages where note='literal from order by ? limit ?,?' order by id`"
);
rbatis::htmlsql_select_page!(unsafe_count_page() -> PageRow => r#"
<select id="unsafe_count_page">
  <if test="do_count == true">`select count(note) from orm_html_pages`</if>
  <if test="do_count == false">`select id,note from orm_html_pages order by id`</if>
</select>"#);

rbatis::htmlsql_select_page!(derived_html_page(minimum:u64) -> PageRow => r#"<select id="derived_html_page">
<if test="do_count == true">`select count(1) from (select id from orm_derived_pages where id >= #{minimum} order by id limit #{page_no},#{page_size}) as page_rows`</if>
<if test="do_count == false">`select id,note from orm_derived_pages where id >= #{minimum} order by id limit #{page_no},#{page_size}`</if>
</select>"#);

#[tokio::test]
#[ignore = "requires independently owned MySQL; derived COUNT template acceptance"]
async fn derived_count_keeps_the_inner_mysql_window_in_the_same_transaction() {
    let mut admin = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE orm_derived_pages(id BIGINT UNSIGNED PRIMARY KEY,note VARCHAR(80) NULL) ENGINE=InnoDB; INSERT INTO orm_derived_pages VALUES(1,'one'),(2,'中文?'),(3,NULL)").execute(&mut admin).await.unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let mut executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let original_id = executor.id();
    let mut cases = Vec::new();
    for (page_no, minimum, count, expected_total, expected_id) in [
        (3, 1, true, 1, Some(3)),
        (2, 1, true, 1, Some(2)),
        (4, 1, true, 0, None),
        (1, 100, true, 0, None),
        (3, 1, false, 0, Some(3)),
    ] {
        let view = RbatisMySqlPageExecutor::new(
            executor,
            rbatis::PageRequest::new(page_no, 1).set_do_count(count),
        )
        .unwrap();
        let result = derived_html_page(&view, view.page_request(), minimum)
            .await
            .unwrap();
        assert_eq!(
            result.total, expected_total,
            "inner window count or binding order changed"
        );
        assert_eq!(result.records.len(), usize::from(expected_id.is_some()));
        if let Some(id) = expected_id {
            assert_eq!(result.records[0].id, id);
            if id == 2 {
                assert_eq!(result.records[0].note.as_deref(), Some("中文?"));
            }
        }
        executor = view.into_executor();
        assert_eq!(executor.id(), original_id);
        if cases.is_empty() {
            sqlx::query("INSERT INTO orm_derived_pages VALUES(4,'external')")
                .execute(&mut admin)
                .await
                .unwrap();
        }
        cases.push(serde_json::json!({"page_no":page_no,"minimum":minimum,"do_count":count,"total":result.total,"rows":result.records}));
    }
    executor.into_transaction().rollback().await.unwrap();
    source.close().await.unwrap();
    if let Some(folder) = std::env::var_os("SEATA_HTML_PAGE_OUT") {
        std::fs::write(std::path::PathBuf::from(folder).join("derived-pages.json"),serde_json::to_vec_pretty(&serde_json::json!({"pid":std::process::id(),"executor_id":original_id,"cases":cases,"external_committed_rows":4})).unwrap()).unwrap();
    }
}

#[tokio::test]
#[ignore = "requires independently owned MySQL; HTML/native template acceptance"]
async fn native_html_and_manual_templates_share_the_original_transaction() {
    let mut admin = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE orm_html_pages(id BIGINT UNSIGNED PRIMARY KEY,note VARCHAR(80) NULL) ENGINE=InnoDB; INSERT INTO orm_html_pages VALUES(1,'literal from order by ? limit ?,?'),(2,'中文?'),(3,NULL)")
        .execute(&mut admin).await.unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None))
        .await
        .unwrap();
    let mut executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let original_id = executor.id();
    let mut records = Vec::new();
    for (page_no, minimum, count, expected_total, expected_id) in [
        (3, 1, true, 3, Some(3)),
        (2, 0, true, 3, Some(2)),
        (4, 1, true, 3, None),
        (1, 100, true, 0, None),
        (1, 1, false, 0, Some(1)),
    ] {
        for mode in ["auto_html", "manual_html", "manual_python"] {
            let page_executor = RbatisMySqlPageExecutor::new(
                executor,
                rbatis::PageRequest::new(page_no, 1).set_do_count(count),
            )
            .unwrap();
            let page = match mode {
                "auto_html" => {
                    auto_html_page(&page_executor, page_executor.page_request(), minimum).await
                }
                "manual_html" => {
                    manual_html_page(&page_executor, page_executor.page_request(), minimum).await
                }
                _ => {
                    manual_python_page(&page_executor, page_executor.page_request(), minimum).await
                }
            }
            .unwrap_or_else(|error| {
                panic!("native {mode} pagination must use the original AT transaction: {error}")
            });
            assert_eq!(page.total, expected_total, "{mode}");
            assert_eq!(
                page.records.len(),
                usize::from(expected_id.is_some()),
                "{mode}"
            );
            if let Some(id) = expected_id {
                assert_eq!(
                    page.records[0].id, id,
                    "{mode}: offset/count parameter order changed"
                );
                match id {
                    3 => assert!(page.records[0].note.is_none()),
                    2 => assert_eq!(page.records[0].note.as_deref(), Some("中文?")),
                    _ => {}
                }
            }
            executor = page_executor.into_executor();
            assert_eq!(executor.id(), original_id);
            if records.is_empty() {
                sqlx::query("INSERT INTO orm_html_pages VALUES(4,'external')")
                    .execute(&mut admin)
                    .await
                    .unwrap();
            }
            records.push(serde_json::json!({"mode":mode,"page_no":page_no,"minimum":minimum,"do_count":count,"total":page.total,"rows":page.records}));
        }
    }
    let page_executor =
        RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 1)).unwrap();
    let literal = literal_python_page(&page_executor, page_executor.page_request())
        .await
        .unwrap();
    assert_eq!(literal.total, 1);
    assert_eq!(literal.records[0].id, 1);
    executor = page_executor.into_executor();
    let page_executor =
        RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 1)).unwrap();
    assert!(
        unsafe_count_page(&page_executor, page_executor.page_request())
            .await
            .is_err()
    );
    executor = page_executor.into_executor();
    executor.into_transaction().rollback().await.unwrap();
    source.close().await.unwrap();
    if let Some(folder) = std::env::var_os("SEATA_HTML_PAGE_OUT") {
        std::fs::write(std::path::PathBuf::from(folder).join("html-pages.json"),serde_json::to_vec_pretty(&serde_json::json!({"pid":std::process::id(),"executor_id":original_id,"cases":records,"literal_predicate_total":1,"count_column_rejected":true,"external_committed_rows":4})).unwrap()).unwrap();
    }
}
