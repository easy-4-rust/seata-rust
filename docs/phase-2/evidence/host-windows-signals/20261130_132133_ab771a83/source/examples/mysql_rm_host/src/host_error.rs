use std::fmt;

/// 仅含静态阶段和独立清理失败标志的宿主错误，不保留原输入或底层错误原文。
/// 对应 Java: 服务初始化/销毁异常职责；Rust 进程退出协议扩展。
#[derive(Debug)]
pub struct HostError {
    pub(crate) code: u8,
    pub(crate) stage: &'static str,
    pub(crate) client_cleanup_failed: bool,
    pub(crate) database_cleanup_failed: bool,
    pub(crate) metrics_cleanup_failed: bool,
    pub(crate) structured_logs_cleanup_failed: bool,
    pub(crate) structured_log_io: Option<crate::host_log_io_failure::HostLogIoFailure>,
}
impl HostError {
    fn new(code: u8, stage: &'static str) -> Self {
        Self {
            code,
            stage,
            client_cleanup_failed: false,
            database_cleanup_failed: false,
            metrics_cleanup_failed: false,
            structured_logs_cleanup_failed: false,
            structured_log_io: None,
        }
    }
    pub(crate) fn usage() -> Self {
        Self::new(64, "usage")
    }
    pub(crate) fn config(stage: &'static str) -> Self {
        Self::new(78, stage)
    }
    pub(crate) fn runtime(stage: &'static str) -> Self {
        Self::new(1, stage)
    }
    /// 参数为调用方固定的进程阶段；返回不保留底层错误或输入的运行失败。
    pub fn process_failure(stage: &'static str) -> Self {
        Self::runtime(stage)
    }
    /// 无参数；返回稳定退出分类：64 用法、78 配置、1 运行失败。
    pub fn exit_code(&self) -> u8 {
        self.code
    }
    /// 无参数；返回固定 schema 1 脱敏诊断值，不含路径、身份或凭据。
    pub fn diagnostic(&self) -> serde_json::Value {
        let mut value = serde_json::json!({"schema_version":1,"event":"error","stage":self.stage,"exit_code":self.code,
            "client_cleanup_failed":self.client_cleanup_failed,"database_cleanup_failed":self.database_cleanup_failed,
            "metrics_cleanup_failed":self.metrics_cleanup_failed});
        if self.structured_logs_cleanup_failed {
            value["structured_logs_cleanup_failed"] = serde_json::Value::Bool(true);
        }
        if let Some(io) = &self.structured_log_io {
            value["structured_log_io"] = serde_json::json!(io);
        }
        value
    }
}
impl fmt::Display for HostError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.stage)
    }
}
impl std::error::Error for HostError {}
