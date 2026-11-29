/// RM 回调及关闭预算，统一文档在角色启动前完成全部校验。
/// 对应 Java: RM 调度配置职责；Rust 文档内部对象。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ClientCallbackConfig {
    pub(crate) timeout_ms: u64,
    pub(crate) maximum_workers: usize,
    pub(crate) maximum_batch: usize,
}
