use crate::StoreError;

/// 有界指数退避、尝试预算和调度资源预算，不把次数预算冒充业务终态。
/// 对应 Java: org.apache.seata.server.coordinator.DefaultCoordinator 的重试调度配置职责。
#[derive(Debug, Clone, Copy)]
pub struct RetryPolicy {
    base_ms: u64,
    maximum_ms: u64,
    pub(crate) maximum_attempts: u32,
    pub(crate) concurrent: usize,
    pub(crate) batch_size: u32,
    pub(crate) interval_ms: u64,
}
impl RetryPolicy {
    /// 参数为初始/最大退避毫秒、尝试上限、并发数、批次大小和轮询毫秒；返回已校验策略。
    pub fn new(
        base_ms: u64,
        maximum_ms: u64,
        maximum_attempts: u32,
        concurrent: usize,
        batch_size: u32,
        interval_ms: u64,
    ) -> Result<Self, StoreError> {
        if base_ms == 0
            || maximum_ms < base_ms
            || maximum_ms > i64::MAX as u64
            || maximum_attempts == 0
            || !(1..=64).contains(&concurrent)
            || !(1..=1024).contains(&batch_size)
            || interval_ms == 0
            || interval_ms > i64::MAX as u64
            || std::time::Instant::now()
                .checked_add(std::time::Duration::from_millis(interval_ms))
                .is_none()
        {
            return Err(StoreError::Invalid);
        }
        Ok(Self {
            base_ms,
            maximum_ms,
            maximum_attempts,
            concurrent,
            batch_size,
            interval_ms,
        })
    }
    /// 参数为从一开始的持久预留次数；返回不会溢出的封顶指数退避毫秒。
    pub fn delay_ms(&self, attempt: u32) -> Result<u64, StoreError> {
        if attempt == 0 {
            return Err(StoreError::Invalid);
        }
        Ok(self
            .base_ms
            .saturating_mul(1u64 << (attempt - 1).min(63))
            .min(self.maximum_ms))
    }
}
