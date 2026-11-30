//! 原生分页宏在同一未提交业务事务内运行，随后交还原执行器供原 TC 准备。
use rbatis::executor::Executor;
use seata_orm_rbatis::{RbatisMySqlExecutor, RbatisMySqlPageExecutor};
#[derive(Debug, serde::Deserialize, serde::Serialize)]
struct PageItem {
    id: u64,
    note: Option<String>,
}
rbatis::pysql_select_page!(page_items() -> PageItem => "`select id,note from orm_items order by id`");
#[rbatis::html_sql(r#"<select id="auto_native_items">`select id,note from orm_items where id >= #{minimum} order by id`</select>"#)]
async fn auto_native_items(
    executor: &dyn Executor,
    page_req: &rbatis::PageRequest,
    minimum: u64,
) -> Result<rbatis::Page<PageItem>, rbatis::Error> {
    rbatis::impled!()
}
rbatis::htmlsql_select_page!(manual_native_items(minimum:u64) -> PageItem => r#"<select id="manual_native_items">
<if test="do_count == true">`select count(1) from orm_items where id >= #{minimum}`</if>
<if test="do_count == false">`select id,note from orm_items where id >= #{minimum} order by id limit #{page_no},#{page_size}`</if>
</select>"#);
rbatis::pysql_select_page!(python_native_items(minimum:u64) -> PageItem => r#"`select `
if do_count == true:
    `count(1)`
if do_count == false:
    `id,note`
` from orm_items where id >= #{minimum}`
if do_count == false:
    ` order by id limit #{page_no},#{page_size}`"#);
rbatis::htmlsql_select_page!(derived_native_items(minimum:u64) -> PageItem => r#"<select id="derived_native_items">
<if test="do_count == true">`select count(1) from (select id from orm_items where id >= #{minimum} order by id limit #{page_no},#{page_size}) as page_rows`</if>
<if test="do_count == false">`select id,note from orm_items where id >= #{minimum} order by id limit #{page_no},#{page_size}`</if>
</select>"#);
pub async fn run(
    executor: RbatisMySqlExecutor,
    expected: &serde_json::Value,
    out: &std::path::Path,
    case: &str,
) -> RbatisMySqlExecutor {
    let original = executor.id();
    let pagination =
        RbatisMySqlPageExecutor::new(executor, rbatis::PageRequest::new(1, 1)).unwrap();
    let page = page_items(&pagination, pagination.page_request())
        .await
        .unwrap();
    let rows = expected.as_array().unwrap();
    assert_eq!(page.total, rows.len() as u64);
    assert_eq!(page.records.len(), rows.len().min(1));
    let ids: Vec<u64> = page.records.iter().map(|row| row.id).collect();
    let expected_ids: Vec<u64> = rows
        .iter()
        .take(1)
        .map(|row| row[0].as_str().unwrap().parse().unwrap())
        .collect();
    assert_eq!(ids, expected_ids);
    let mut executor = pagination.into_executor();
    assert_eq!(executor.id(), original);
    std::fs::write(out.join(format!("{case}.pagination.json")), serde_json::to_vec_pretty(&serde_json::json!({"total":page.total,"ids":ids,"executor_before":original,"executor_after":executor.id(),"page_no":1,"page_size":1})).unwrap()).unwrap();
    if std::env::var_os("SEATA_RBATIS_HTML_PAGE").is_some() {
        let mut templates = Vec::new();
        let mut modes = vec!["html_auto", "html_manual", "python_manual"];
        if std::env::var_os("SEATA_RBATIS_DERIVED_PAGE").is_some() {
            modes.push("html_derived");
        }
        for mode in modes {
            let view = RbatisMySqlPageExecutor::new(
                executor,
                rbatis::PageRequest::new((rows.len() as u64).max(1), 1),
            )
            .unwrap();
            let result = match mode {
                "html_auto" => auto_native_items(&view, view.page_request(), 1).await,
                "html_manual" => manual_native_items(&view, view.page_request(), 1).await,
                "html_derived" => derived_native_items(&view, view.page_request(), 1).await,
                _ => python_native_items(&view, view.page_request(), 1).await,
            }
            .unwrap();
            assert_eq!(
                result.total,
                if mode == "html_derived" {
                    rows.len().min(1) as u64
                } else {
                    rows.len() as u64
                }
            );
            let ids: Vec<u64> = result.records.iter().map(|r| r.id).collect();
            let expected_ids: Vec<u64> = rows
                .last()
                .into_iter()
                .map(|r| r[0].as_str().unwrap().parse().unwrap())
                .collect();
            assert_eq!(ids, expected_ids);
            executor = view.into_executor();
            assert_eq!(executor.id(), original);
            templates.push(serde_json::json!({"mode":mode,"total":result.total,"ids":ids,"executor_before":original,"executor_after":executor.id()}));
        }
        std::fs::write(
            out.join(format!("{case}.html-pagination.json")),
            serde_json::to_vec_pretty(&templates).unwrap(),
        )
        .unwrap();
    }
    executor
}
