use axum::{
    http::{header, StatusCode},
    response::{IntoResponse, Response},
};
use seata_tm::HttpPropagationError;

/// 原 HTTP 传播错误及本框架头容量错误，不保留头、XID 或业务内容。
/// 对应 Java: TransactionPropagationInterceptor 入口异常的 Rust/Axum 适配扩展。
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum AxumPropagationError {
    /// 核心传播器的固定错误，不改写原语义。
    #[error(transparent)]
    Propagation(#[from] HttpPropagationError),
    /// 出站集合已满，无法加入当前身份；原字段内容保持。
    #[error("HTTP transaction header capacity exceeded")]
    HeaderCapacity,
}
impl IntoResponse for AxumPropagationError {
    fn into_response(self) -> Response {
        let body = match self {
            Self::Propagation(HttpPropagationError::DuplicateXid) => {
                r#"{"error":"duplicate_transaction_identity"}"#
            }
            Self::Propagation(HttpPropagationError::InvalidXid) => {
                r#"{"error":"invalid_transaction_identity"}"#
            }
            Self::Propagation(HttpPropagationError::UnsupportedBranchType) => {
                r#"{"error":"unsupported_transaction_branch_type"}"#
            }
            Self::Propagation(HttpPropagationError::UnsupportedGlobalLock) => {
                r#"{"error":"unsupported_global_lock"}"#
            }
            Self::HeaderCapacity => r#"{"error":"transaction_header_capacity"}"#,
        };
        (
            StatusCode::BAD_REQUEST,
            [(header::CONTENT_TYPE, "application/json")],
            body,
        )
            .into_response()
    }
}
