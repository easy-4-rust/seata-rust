/// HTTP AT 传播的有界错误种类；不携带请求头、XID 或业务内容。
/// 对应 Java: TransactionPropagationInterceptor 的入口；Rust 增加歧义与模式校验。
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum HttpPropagationError {
    /// 请求存在多个事务身份字段，即使值相同也不能选择其中一个。
    #[error("duplicate HTTP transaction identity")]
    DuplicateXid,
    /// HTTP 文本不能无损表示该 XID，或原 XID 校验失败。
    #[error("invalid HTTP transaction identity")]
    InvalidXid,
    /// 分支类型字段重复，或不是本适配器支持的 AT 类型。
    #[error("unsupported or ambiguous HTTP branch type")]
    UnsupportedBranchType,
    /// 本适配器未实现无事务全局锁标记，不能静默忽略。
    #[error("HTTP global-lock propagation is not supported")]
    UnsupportedGlobalLock,
}
