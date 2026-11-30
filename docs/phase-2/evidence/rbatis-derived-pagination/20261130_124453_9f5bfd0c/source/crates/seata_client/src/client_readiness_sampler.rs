use crate::{ClientReadiness, ClientReadinessError};
use seata_transport::PoolSampler;
use std::time::Duration;
use tokio::time::Instant;

/// 不授予请求、关闭或恢复能力的只读就绪采样器；不保留日志拥有权。
/// 对应 Java: NettyClientChannelManager 监控职责；Rust 生命周期外观察扩展。
#[derive(Clone)]
pub struct ClientReadinessSampler {
    pub(crate) tm: Option<PoolSampler>,
    pub(crate) rm: Option<PoolSampler>,
}
impl ClientReadinessSampler {
    /// 无参数；核验原池当前代际/资源修订后返回诊断采样，不作为发送授权。
    pub fn snapshot(&self) -> ClientReadiness {
        let tm = self.tm.as_ref().map(PoolSampler::snapshot);
        let rm = self.rm.as_ref().map(PoolSampler::snapshot);
        ClientReadiness {
            tm_ready: tm.as_ref().map(|pool| pool.ready()),
            rm_ready: rm.as_ref().map(|pool| pool.ready()),
            closed: tm.as_ref().is_some_and(|pool| pool.closed)
                || rm.as_ref().is_some_and(|pool| pool.closed),
        }
    }
    /// 参数为总等待预算；返回全部启用角色就绪的采样或有界错误。
    /// 需要启用时间的 Tokio 运行时；取消只取消观察，不关闭原拥有者。
    pub async fn wait_ready(
        &self,
        timeout: Duration,
    ) -> Result<ClientReadiness, ClientReadinessError> {
        if timeout.is_zero() {
            return Err(ClientReadinessError::InvalidTimeout);
        }
        let deadline = Instant::now()
            .checked_add(timeout)
            .ok_or(ClientReadinessError::InvalidTimeout)?;
        self.wait_until(deadline).await
    }
    /// 参数为同一 Tokio 单调时钟的绝对期限；返回就绪采样，期限后不发布成功。
    pub(crate) async fn wait_until(
        &self,
        deadline: Instant,
    ) -> Result<ClientReadiness, ClientReadinessError> {
        if tokio::runtime::Handle::try_current().is_err() {
            return Err(ClientReadinessError::NoRuntime);
        }
        loop {
            let last = self.snapshot();
            if last.is_closed() {
                return Err(ClientReadinessError::Closed { last });
            }
            let now = Instant::now();
            // 即使同一轮看到了 ready，也不能在绝对期限之后发布成功。
            if now >= deadline {
                return Err(ClientReadinessError::TimedOut { last });
            }
            if last.is_ready() {
                return Ok(last);
            }
            tokio::time::sleep_until(std::cmp::min(deadline, now + Duration::from_millis(10)))
                .await;
        }
    }
}
impl std::fmt::Debug for ClientReadinessSampler {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.snapshot().fmt(f)
    }
}
