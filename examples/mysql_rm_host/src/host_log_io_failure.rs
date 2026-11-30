use seata_observability::{StructuredLogFileError, StructuredLogFileStage};
use std::time::{SystemTime, UNIX_EPOCH};

/// 仅保留真实文件 I/O 的固定分类和确认前缀，不保留路径、正文或原错误文本。
/// 对应 Java: 日志输出失败诊断职责；Rust 宿主脱敏诊断扩展。
#[derive(Debug, Clone, serde::Serialize)]
pub(crate) struct HostLogIoFailure {
    stage: &'static str,
    kind: String,
    os_error: Option<i32>,
    observed_unix_millis: u64,
    received_records: u64,
    written_records: u64,
    synchronized_records: u64,
    written_bytes: u64,
    current_record_may_be_partial: bool,
}
impl HostLogIoFailure {
    /// 参数为原任务实际错误；仅 I/O 返回脱敏事实，其他错误不增加诊断字段。
    pub(crate) fn capture(error: StructuredLogFileError) -> Option<Self> {
        let StructuredLogFileError::Io {
            stage,
            kind,
            os_error,
            progress,
            current_record_may_be_partial,
        } = error
        else {
            return None;
        };
        Some(Self {
            stage: match stage {
                StructuredLogFileStage::Metadata => "metadata",
                StructuredLogFileStage::Position => "position",
                StructuredLogFileStage::Write => "write",
                StructuredLogFileStage::Flush => "flush",
                StructuredLogFileStage::Sync => "sync",
                StructuredLogFileStage::RotationOpen => "rotation_open",
                StructuredLogFileStage::Retention => "retention",
            },
            kind: format!("{kind:?}"),
            os_error,
            observed_unix_millis: SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|elapsed| u64::try_from(elapsed.as_millis()).unwrap_or(u64::MAX))
                .unwrap_or(0),
            received_records: progress.received_records,
            written_records: progress.written_records,
            synchronized_records: progress.synchronized_records,
            written_bytes: progress.written_bytes,
            current_record_may_be_partial,
        })
    }
}
