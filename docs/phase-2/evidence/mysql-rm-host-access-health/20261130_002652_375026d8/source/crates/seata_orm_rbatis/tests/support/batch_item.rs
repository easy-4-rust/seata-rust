//! 原生批量模型故意省略空字段，验证后行出现的列和绑定位置。
use rbatis::{
    executor::Executor,
    rbdc::{db::ExecResult, Bytes, Decimal},
};

#[derive(Clone, Debug, serde::Serialize, serde::Deserialize)]
pub struct BatchItem {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub id: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub v: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
    pub amount: Decimal,
    pub bytes: Bytes,
    pub payload: String,
}
rbatis::crud!(BatchItem {}, "orm_items");

pub fn models(id: &str) -> Vec<BatchItem> {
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
        .map(|i| BatchItem {
            id: if matches!(id, "batch_mixed" | "batch_sparse") && i == 1 {
                Some(1000)
            } else {
                None
            },
            v: if id == "batch_sparse" && i == 0 {
                None
            } else {
                values[i]
            },
            note: if id == "batch_sparse" && i == 0 {
                None
            } else {
                notes[i].map(str::to_owned)
            },
            amount: amounts[i].parse().unwrap(),
            bytes: Bytes::from(vec![0, 255, 0, (i + 1) as u8]),
            payload: payloads[i].to_string(),
        })
        .collect()
}
pub async fn write(id: &str, executor: &dyn Executor) -> Result<ExecResult, rbatis::Error> {
    BatchItem::insert_batch(
        executor,
        &models(id),
        if id == "batch_chunked" { 2 } else { 0 },
    )
    .await
}
