//! 原生 HTML 自动分页与手写 COUNT/分页模板必须复用同一个真实 AT 事务。
// 上游宏生成 pub 函数，不能传入 doc 属性；只豁免此现场测试。
#![allow(clippy::unwrap_used, clippy::expect_used, missing_docs)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
use rbatis::executor::Executor;
use seata_orm_rbatis::{RbatisMySqlExecutor, RbatisMySqlPageExecutor};

/// 保留 NULL 与原生 u64 的分页行；对应 Java: 无直接对象，Rust 测试模型。
#[derive(Debug, serde::Deserialize, serde::Serialize)]
struct PageRow { id: u64, note: Option<String> }

#[rbatis::html_sql(r#"<select id="auto_html_page">
    `select id,note from orm_html_pages`
    <if test="minimum > 0">` where id >= #{minimum}`</if>
    ` order by id`
</select>"#)]
async fn auto_html_page(executor: &dyn Executor, page_req: &rbatis::PageRequest, minimum: u64) -> Result<rbatis::Page<PageRow>, rbatis::Error> {
    rbatis::impled!()
}
rbatis::htmlsql_select_page!(manual_html_page(minimum: u64) -> PageRow => r#"
<select id="manual_html_page">
  <if test="do_count == true">`select count(1) from orm_html_pages where id >= #{minimum}`</if>
  <if test="do_count == false">`select id,note from orm_html_pages where id >= #{minimum} order by id limit #{page_no},#{page_size}`</if>
</select>"#);
rbatis::pysql_select_page!(manual_python_page(minimum: u64) -> PageRow =>
    "if do_count:
        `select count(1) from orm_html_pages where id >= #{minimum}`
    if !do_count:
        `select id,note from orm_html_pages where id >= #{minimum} order by id limit #{page_no},#{page_size}`"
);

#[tokio::test]
#[ignore = "requires independently owned MySQL; HTML/native template acceptance"]
async fn native_html_and_manual_templates_share_the_original_transaction() {
    let mut admin = owned_mysql::admin().await;
    sqlx::raw_sql("CREATE TABLE orm_html_pages(id BIGINT UNSIGNED PRIMARY KEY,note VARCHAR(80) NULL) ENGINE=InnoDB; INSERT INTO orm_html_pages VALUES(1,'literal from order by ? limit ?,?'),(2,'中文?'),(3,NULL)")
        .execute(&mut admin).await.unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(owned_mysql::options(None)).await.unwrap();
    let mut executor = RbatisMySqlExecutor::new(source.begin().await.unwrap());
    let original_id = executor.id();
    let mut records = Vec::new();
    for mode in ["auto_html", "manual_html", "manual_python"] {
        let page_executor = RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(3, 1)).unwrap();
        let page = match mode {
            "auto_html" => auto_html_page(&page_executor, page_executor.page_request(), 1).await,
            "manual_html" => manual_html_page(&page_executor, page_executor.page_request(), 1).await,
            _ => manual_python_page(&page_executor, page_executor.page_request(), 1).await,
        }.unwrap_or_else(|error| panic!("native {mode} pagination must use the original AT transaction: {error}"));
        assert_eq!(page.total, 3, "{mode}");
        assert_eq!(page.records.len(), 1, "{mode}");
        assert_eq!(page.records[0].id, 3, "{mode}: offset/count parameter order changed");
        assert!(page.records[0].note.is_none());
        executor = page_executor.into_executor();
        assert_eq!(executor.id(), original_id);
        records.push(serde_json::json!({"mode":mode,"total":page.total,"ids":[page.records[0].id],"note":page.records[0].note}));
    }
    executor.into_transaction().rollback().await.unwrap();
    source.close().await.unwrap();
    if let Some(folder) = std::env::var_os("SEATA_HTML_PAGE_OUT") {
        std::fs::write(std::path::PathBuf::from(folder).join("html-pages.json"),serde_json::to_vec_pretty(&serde_json::json!({"pid":std::process::id(),"executor_id":original_id,"cases":records})).unwrap()).unwrap();
    }
}
