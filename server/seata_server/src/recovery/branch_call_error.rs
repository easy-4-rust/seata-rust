/// 出站分支调用失败边界，不展示连接、业务上下文或对端错误文本。
/// 对应 Java: org.apache.seata.core.exception.TransactionException 的分支远程调用职责。
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum BranchCallError {
    /// 调用不可用或响应可能丢失；不能推断业务未执行。
    #[error("branch response unavailable; original identity requires retry")]
    Unavailable,
    /// 原响应 Failed 前缀，不能用后面的成功状态覆盖。
    #[error("branch response rejected the request")]
    Rejected,
    /// 响应或连接路由身份不匹配。
    #[error("branch response or route identity mismatch")]
    IdentityMismatch,
    /// 本地输入缺少必要的原身份或期限。
    #[error("invalid branch invocation input")]
    InvalidInput,
}
