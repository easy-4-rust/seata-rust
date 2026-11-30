use crate::HostError;
use seata_observability::{
    StructuredLogConfig, StructuredLogFileConfig, StructuredLogRotationConfig,
};
use std::{path::PathBuf, time::Duration};

/// 显式单文件日志预算与部署路径，不在反序列化或校验期间创建文件。
/// 对应 Java: 日志输出部署配置职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct HostLoggingSettings {
    pub(crate) path: PathBuf,
    pub(crate) capacity: usize,
    pub(crate) maximum_record_bytes: usize,
    pub(crate) maximum_file_bytes: u64,
    pub(crate) records_per_sync: u64,
    pub(crate) sync_interval_ms: u64,
    pub(crate) shutdown_timeout_ms: u64,
    pub(crate) rotation_files: Option<usize>,
}
impl HostLoggingSettings {
    /// 无参数；返回已校验的原订阅与文件预算，不执行文件写入。
    pub(crate) fn validate(
        &self,
    ) -> Result<(StructuredLogConfig, StructuredLogFileConfig), HostError> {
        let invalid = || HostError::config("structured_logging");
        if !self.path.is_absolute()
            || self.path.file_name().is_none()
            || !self.path.parent().is_some_and(std::path::Path::is_dir)
            || !(1..=60_000).contains(&self.shutdown_timeout_ms)
        {
            return Err(invalid());
        }
        let queue = StructuredLogConfig::new(self.capacity, self.maximum_record_bytes)
            .map_err(|_| invalid())?;
        let file = StructuredLogFileConfig::new(
            self.maximum_file_bytes,
            self.records_per_sync,
            Duration::from_millis(self.sync_interval_ms),
        )
        .map_err(|_| invalid())?;
        if let Some(files) = self.rotation_files {
            StructuredLogRotationConfig::new(files)
                .and_then(|rotation| rotation.validate_file_budget(file))
                .map_err(|_| invalid())?;
        }
        Ok((queue, file))
    }
}
