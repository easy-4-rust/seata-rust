use crate::{StructuredLogFileConfig, StructuredLogFileError};

/// 显式分段留存预算，包含当前段；不创建目录或授予既有文件清理权限。
/// 对应 Java: 无直接对象；WP07 Rust 日志轮转配置扩展。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StructuredLogRotationConfig {
    pub(crate) maximum_files: u64,
}
impl StructuredLogRotationConfig {
    /// 参数为包含当前段的文件数 2–64；返回已校验的配置，不执行文件操作。
    pub fn new(maximum_files: usize) -> Result<Self, StructuredLogFileError> {
        if !(2..=64).contains(&maximum_files) {
            return Err(StructuredLogFileError::InvalidConfiguration);
        }
        Ok(Self {
            maximum_files: maximum_files as u64,
        })
    }
    /// 参数为原单段预算；含一个临时新段的总预算不超过 1 GiB，否则返回配置错误。
    pub fn validate_file_budget(
        self,
        file: StructuredLogFileConfig,
    ) -> Result<(), StructuredLogFileError> {
        if file
            .maximum_bytes
            .checked_mul(self.maximum_files + 1)
            .is_none_or(|n| n > 1_073_741_824)
        {
            return Err(StructuredLogFileError::InvalidConfiguration);
        }
        Ok(())
    }
}
