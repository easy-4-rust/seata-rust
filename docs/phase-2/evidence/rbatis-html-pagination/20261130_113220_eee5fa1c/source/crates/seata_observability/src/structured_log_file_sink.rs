use crate::{
    log_file_progress::LogFileProgress, log_rotation::LogRotation, StructuredLogFileConfig,
    StructuredLogFileError, StructuredLogFileReport, StructuredLogFileShutdown,
    StructuredLogFileStage, StructuredLogReceiver, StructuredLogRotationConfig,
};
use std::{sync::Arc, time::Duration};
use tokio::{sync::oneshot, task::JoinHandle};
/// 显式拥有唯一文件任务的控制器；超时不丢弃原 JoinHandle，不自动创建路径或重放。
/// 对应 Java: 无直接对象；WP07 Rust 有界单文件输出器。
pub struct StructuredLogFileSink {
    worker: Option<JoinHandle<Result<StructuredLogFileReport, StructuredLogFileError>>>,
    stop: Option<oneshot::Sender<()>>,
    progress: Arc<LogFileProgress>,
    terminal: Option<Result<StructuredLogFileReport, StructuredLogFileError>>,
}
impl StructuredLogFileSink {
    /// 参数为唯一消费者、调用方独占的空普通文件及预算；返回已启动的异步输出器。
    /// 不创建路径或截断文件；无 runtime 返回错误，目标校验及 I/O 错误由 wait/shutdown 取得。
    pub fn start(
        receiver: StructuredLogReceiver,
        file: std::fs::File,
        config: StructuredLogFileConfig,
    ) -> Result<Self, StructuredLogFileError> {
        Self::start_worker(receiver, file, config, None)
    }
    /// 参数为唯一消费者、绝对新目录、单段预算和留存文件数；返回复用原 worker 的轮转输出器。
    /// 拒绝既有目录和总量超额配置；父目录与同 UID 须可信。累计报告包含已经按策略删除的段。
    pub fn start_rotating(
        receiver: StructuredLogReceiver,
        directory: impl AsRef<std::path::Path>,
        config: StructuredLogFileConfig,
        rotation: StructuredLogRotationConfig,
    ) -> Result<Self, StructuredLogFileError> {
        rotation.validate_file_budget(config)?;
        let directory = directory.as_ref();
        if !directory.is_absolute()
            || directory.file_name().is_none()
            || !directory.parent().is_some_and(std::path::Path::is_dir)
        {
            return Err(StructuredLogFileError::InvalidConfiguration);
        }
        tokio::runtime::Handle::try_current()
            .map_err(|_| StructuredLogFileError::RuntimeRequired)?;
        let (state, file) = LogRotation::create(directory, rotation).map_err(|e| {
            StructuredLogFileError::io(
                e,
                StructuredLogFileStage::RotationOpen,
                StructuredLogFileReport::default(),
            )
        })?;
        Self::start_worker(receiver, file, config, Some(state))
    }
    fn start_worker(
        receiver: StructuredLogReceiver,
        file: std::fs::File,
        config: StructuredLogFileConfig,
        rotation: Option<LogRotation>,
    ) -> Result<Self, StructuredLogFileError> {
        let handle = tokio::runtime::Handle::try_current()
            .map_err(|_| StructuredLogFileError::RuntimeRequired)?;
        let (tx, rx) = oneshot::channel();
        let progress = Arc::new(LogFileProgress::default());
        let worker = handle.spawn(crate::log_file_worker::run_with_rotation(
            receiver,
            file,
            config,
            rx,
            progress.clone(),
            rotation,
        ));
        Ok(Self {
            worker: Some(worker),
            stop: Some(tx),
            progress,
            terminal: None,
        })
    }
    /// 无参数；请求原任务停止接纳并排空，不将请求发出等同于已停止或已同步。
    pub fn request_shutdown(&mut self) {
        if let Some(stop) = self.stop.take() {
            let _ = stop.send(());
        }
    }
    /// 无参数；返回只读确认前缀快照，不证明无在途 I/O。
    pub fn progress(&self) -> StructuredLogFileReport {
        self.progress.snapshot()
    }
    /// 无参数；等待原任务的成功或错误，可取消等待而保留句柄；重复观察使用缓存结果。
    pub async fn wait(&mut self) -> Result<StructuredLogFileReport, StructuredLogFileError> {
        if let Some(result) = self.terminal {
            return result;
        }
        let result = match self.worker.as_mut() {
            Some(worker) => worker.await.unwrap_or_else(|_| {
                Err(StructuredLogFileError::WorkerOutcomeUnknown {
                    last_observed: self.progress.snapshot(),
                })
            }),
            None => Err(StructuredLogFileError::WorkerOutcomeUnknown {
                last_observed: self.progress.snapshot(),
            }),
        };
        self.worker.take();
        self.terminal = Some(result);
        result
    }
    /// 参数为 0–60s 等待预算；超时返回 Pending 并保留同一任务，完成后返回最终同步报告。
    pub async fn shutdown(
        &mut self,
        budget: Duration,
    ) -> Result<StructuredLogFileShutdown, StructuredLogFileError> {
        if budget > Duration::from_secs(60) {
            return Err(StructuredLogFileError::InvalidConfiguration);
        }
        self.request_shutdown();
        match tokio::time::timeout(budget, self.wait()).await {
            Ok(result) => result.map(StructuredLogFileShutdown::Complete),
            Err(_) => Ok(StructuredLogFileShutdown::Pending),
        }
    }
}
impl Drop for StructuredLogFileSink {
    fn drop(&mut self) {
        self.request_shutdown();
    }
}
impl std::fmt::Debug for StructuredLogFileSink {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("StructuredLogFileSink")
            .field("progress", &self.progress.snapshot())
            .field("terminal", &self.terminal)
            .finish_non_exhaustive()
    }
}

#[cfg(test)]
#[path = "structured_log_file_sink_tests.rs"]
mod tests;
