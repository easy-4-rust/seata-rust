use crate::{ClientBuildError, ClientReadinessError, ClientShutdownError};
use std::fmt;

/// 配置输入与启动/清理的分层错误；默认诊断不包含文档、凭据或底层原始错误。
/// 对应 Java: Configuration 配置异常；Rust 启动生命周期扩展。
pub struct ClientConfigError {
    pub(crate) reason: &'static str,
    pub(crate) position: Option<(usize, usize)>,
    pub(crate) build: Option<Box<ClientBuildError>>,
    pub(crate) readiness: Option<ClientReadinessError>,
    pub(crate) shutdown: Option<Box<ClientShutdownError>>,
}
impl ClientConfigError {
    /// 参数为代码内固定诊断；返回不包含原文或底层错误的初始错误。
    pub(crate) fn invalid(reason: &'static str) -> Self {
        Self {
            reason,
            position: None,
            build: None,
            readiness: None,
            shutdown: None,
        }
    }
    /// 无参数；返回固定错误分类，不包含来自配置值的文本。
    pub fn reason(&self) -> &'static str {
        self.reason
    }
    /// 无参数；返回 JSON 错误行列，仅语法/文档结构错误具有位置。
    pub fn document_position(&self) -> Option<(usize, usize)> {
        self.position
    }
    /// 无参数；返回本地拥有者建立失败的原原因，供显式受控诊断。
    pub fn build_error(&self) -> Option<&ClientBuildError> {
        self.build.as_deref()
    }
    /// 无参数；返回登记就绪失败原因，不代表业务结果。
    pub fn readiness_error(&self) -> Option<&ClientReadinessError> {
        self.readiness.as_ref()
    }
    /// 无参数；返回就绪失败后独立的关闭错误，未发生则为 None。
    pub fn shutdown_error(&self) -> Option<&ClientShutdownError> {
        self.shutdown.as_deref()
    }
}
impl fmt::Display for ClientConfigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.reason)
    }
}
impl fmt::Debug for ClientConfigError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("ClientConfigError")
            .field("reason", &self.reason)
            .field("position", &self.position)
            .field("build_failed", &self.build.is_some())
            .field("readiness_failed", &self.readiness.is_some())
            .field("shutdown_failed", &self.shutdown.is_some())
            .finish()
    }
}
impl std::error::Error for ClientConfigError {}
