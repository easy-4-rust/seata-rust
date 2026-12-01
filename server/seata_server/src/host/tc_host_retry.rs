use crate::{RetryPolicy, TcHostError};
/// 显式后台重试预算，不以次数预算改变业务终态。
/// 对应 Java: DefaultCoordinator 调度配置职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostRetry {
    base_ms: u64,
    maximum_ms: u64,
    maximum_attempts: u32,
    pub(super) concurrent: usize,
    batch_size: u32,
    interval_ms: u64,
}
impl TcHostRetry {
    pub(super) fn build(self) -> Result<RetryPolicy, TcHostError> {
        RetryPolicy::new(
            self.base_ms,
            self.maximum_ms,
            self.maximum_attempts,
            self.concurrent,
            self.batch_size,
            self.interval_ms,
        )
        .map_err(|_| TcHostError::Invalid)
    }
}
