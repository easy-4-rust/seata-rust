use crate::{host_logging_settings::HostLoggingSettings, HostError};
use seata_observability::{
    StructuredLogFileReport, StructuredLogFileShutdown, StructuredLogFileSink,
    StructuredLogSampler, StructuredLogSubscriber,
};
use std::{fs::OpenOptions, time::Duration};

/// 拥有进程级显式订阅器的唯一文件任务，要求业务资源关闭后再排空并同步。
/// 对应 Java: 日志生命周期与服务停止钩子职责；Rust 宿主扩展。
pub struct HostLog {
    sink: StructuredLogFileSink,
    timeout: Duration,
}
impl HostLog {
    /// 参数为已校验的部署设置；返回进程输出控制器及只读采样器，不替换既有全局订阅器。
    pub(crate) async fn start(
        settings: HostLoggingSettings,
    ) -> Result<(Self, StructuredLogSampler), HostError> {
        let (queue, file_config) = settings.validate()?;
        let mut options = OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let file = options
            .open(settings.path)
            .map_err(|_| HostError::runtime("structured_log_open"))?;
        let (subscriber, receiver, sampler) = StructuredLogSubscriber::channel(queue);
        let sink = StructuredLogFileSink::start(receiver, file, file_config)
            .map_err(|_| HostError::runtime("structured_log_start"))?;
        let logs = Self {
            sink,
            timeout: Duration::from_millis(settings.shutdown_timeout_ms),
        };
        if tracing::subscriber::set_global_default(subscriber).is_err() {
            return match logs
                .finish(Err(HostError::runtime("structured_log_subscriber")))
                .await
            {
                Err(error) => Err(error),
                Ok(_) => Err(HostError::runtime("structured_log_subscriber")),
            };
        }
        Ok((logs, sampler))
    }
    /// 无参数；等待同一文件任务意外结束并返回固定运行错误，不取消或重建原任务。
    /// 取消本次等待不请求停止，之后仍可继续等待或执行 finish；只观察结束，不授权恢复业务。
    pub async fn wait_failure(&mut self) -> HostError {
        let _ = self.sink.wait().await;
        let mut error = HostError::runtime("structured_log_worker");
        error.structured_logs_cleanup_failed = true;
        error
    }
    /// 参数为业务资源的关闭结果；消费控制器并返回排空/同步报告，保留业务错误和独立日志失败标志。
    /// 超时不声称完成，不自动重开文件；调用者不得输出 clean stop。
    pub async fn finish(
        mut self,
        result: Result<(), HostError>,
    ) -> Result<StructuredLogFileReport, HostError> {
        if let Ok(StructuredLogFileShutdown::Complete(report)) =
            self.sink.shutdown(self.timeout).await
        {
            if report.written_records == report.synchronized_records {
                return result.map(|()| report);
            }
        }
        let mut error = result
            .err()
            .unwrap_or_else(|| HostError::runtime("structured_log_shutdown"));
        error.structured_logs_cleanup_failed = true;
        Err(error)
    }
}
