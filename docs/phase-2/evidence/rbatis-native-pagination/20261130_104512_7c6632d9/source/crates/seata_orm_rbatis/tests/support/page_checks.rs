//! 原生分页宏在同一未提交业务事务内运行，随后交还原执行器供原 TC 准备。
use rbatis::executor::Executor;
use seata_orm_rbatis::{RbatisMySqlExecutor, RbatisMySqlPageExecutor};
#[derive(Debug, serde::Deserialize, serde::Serialize)]
struct PageItem {
    id: u64,
    note: Option<String>,
}
rbatis::pysql_select_page!(page_items() -> PageItem => "`select id,note from orm_items order by id`");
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
    let executor = pagination.into_executor();
    assert_eq!(executor.id(), original);
    std::fs::write(out.join(format!("{case}.pagination.json")), serde_json::to_vec_pretty(&serde_json::json!({"total":page.total,"ids":ids,"executor_before":original,"executor_after":executor.id(),"page_no":1,"page_size":1})).unwrap()).unwrap();
    executor
}
