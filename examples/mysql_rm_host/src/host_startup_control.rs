use crate::{HostError, MySqlRmHost};
use std::{
    future::Future,
    sync::{
        atomic::{AtomicU8, Ordering},
        Arc,
    },
};

/// 一次性启动接纳控制器；关闭请求不代表资源已清理，完成位不代表启动成功。
/// 对应 Java: 服务初始化与销毁协调职责；Rust 显式启动生命周期扩展。
#[derive(Debug, Clone)]
pub struct HostStartupControl(Arc<AtomicU8>);
impl HostStartupControl {
    /// 无参数；返回尚未被任何初始化使用的控制器。
    pub fn new() -> Self {
        Self(Arc::new(AtomicU8::new(0)))
    }
    /// 无参数；原子关闭尚未结束的启动接纳，返回是否首次接受请求，不中断在途 I/O。
    pub fn close(&self) -> bool {
        let mut state = self.0.load(Ordering::Acquire);
        while state < 2 {
            match self
                .0
                .compare_exchange_weak(state, 2, Ordering::AcqRel, Ordering::Acquire)
            {
                Ok(_) => return true,
                Err(current) => state = current,
            }
        }
        false
    }
    /// 无参数；返回是否已经接受关闭请求，不证明原初始化或资源清理完成。
    pub fn is_closed(&self) -> bool {
        self.0.load(Ordering::Acquire) == 2
    }
    /// 无参数；返回初始化正常结束（成功或失败）的线性化标记，实际结果仍由原 Future 返回。
    pub fn is_finished(&self) -> bool {
        self.0.load(Ordering::Acquire) == 3
    }
    /// 无参数；独占领取本次启动，拒绝关闭、重复或并发复用。
    pub(crate) fn claim(&self) -> Result<(), HostError> {
        self.0
            .compare_exchange(0, 1, Ordering::AcqRel, Ordering::Acquire)
            .map(|_| ())
            .map_err(|state| {
                HostError::runtime(if state == 2 {
                    "startup_cancelled"
                } else {
                    "startup_control_used"
                })
            })
    }
    /// 无参数；返回完成是否先于关闭取得线性化位置，不创建新资源。
    pub(crate) fn finish(&self) -> bool {
        self.0
            .compare_exchange(1, 3, Ordering::AcqRel, Ordering::Acquire)
            .is_ok()
    }
    /// 参数为同一个初始化 Future 和原停止原因；等待真实清理，返回保留原阶段且合并清理标志的错误。
    /// 当前步骤使用原有预算；取消本次等待不证明完成，不授权重建初始化或恢复事务。
    pub async fn cancel_and_wait(
        &self,
        starting: impl Future<Output = Result<MySqlRmHost, HostError>>,
        mut cause: HostError,
    ) -> HostError {
        self.close();
        let result = match starting.await {
            Ok(host) => host.shutdown().await,
            Err(error) => Err(error),
        };
        if let Err(error) = result {
            cause.client_cleanup_failed |= error.client_cleanup_failed;
            cause.database_cleanup_failed |= error.database_cleanup_failed;
            cause.metrics_cleanup_failed |= error.metrics_cleanup_failed;
            cause.structured_logs_cleanup_failed |= error.structured_logs_cleanup_failed;
            if cause.structured_log_io.is_none() {
                cause.structured_log_io = error.structured_log_io;
            }
        }
        cause
    }
}
impl Default for HostStartupControl {
    fn default() -> Self {
        Self::new()
    }
}
