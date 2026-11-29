use crate::ClientReadiness;
use std::fmt;

/// 就绪观察的配置、运行时、关闭和期限错误，不推断业务事务结果。
/// 对应 Java: 客户端初始化等待；Rust 有界只读观察扩展。
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ClientReadinessError {
    /// 等待预算不是正数或不能由单调时钟表达。
    InvalidTimeout,
    /// 调用位置没有 Tokio 运行时；有效等待仍要求启用时间驱动。
    NoRuntime,
    /// 原拥有者已关闭，附最后一次只读采样。
    Closed {
        /// 最后采样，不含登记身份、凭据或资源名。
        last: ClientReadiness,
    },
    /// 期限内未观察到全部启用角色就绪，不说明任何业务提交结果。
    TimedOut {
        /// 最后采样，不含登记身份、凭据或资源名。
        last: ClientReadiness,
    },
}
impl fmt::Display for ClientReadinessError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::InvalidTimeout => "positive finite readiness timeout required",
            Self::NoRuntime => "Tokio runtime with time enabled required",
            Self::Closed { .. } => "client owner closed before readiness",
            Self::TimedOut { .. } => "client registration readiness deadline elapsed",
        })
    }
}
impl std::error::Error for ClientReadinessError {}
