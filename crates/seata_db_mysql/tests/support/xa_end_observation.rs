//! 原 XA 联试共享的类型与指标观测，不参与产品事务控制。
use seata_protocol::GlobalStatus;
use seata_tm::{TmError, TmOperationMetrics, TransactionCompletion};
/// 参数为真实 TM 返回；输出实际变体的脱敏字段，不把状态缺失当成未知，也不签发恢复权限。
pub fn end_observation(result: &Result<TransactionCompletion, TmError>) -> serde_json::Value {
    match result {
        Ok(TransactionCompletion::Observed { xid, outcome }) => serde_json::json!({
            "kind":"observed", "xid":xid.as_str(), "status":format!("{:?}",outcome.status()),
            "status_code":outcome.status().to_java_v1(), "result_code":outcome.response().result_code.to_java_v1(),
            "exception_code":outcome.response().transaction_exception_code.to_java_v1(), "message":outcome.response().msg.as_deref()}),
        Err(TmError::UnknownOutcome {
            operation,
            xid,
            source,
            ..
        }) => serde_json::json!({
            "kind":"unknown", "operation":format!("{operation:?}"), "xid":xid.as_ref().map(seata_tm::Xid::as_str),
            "request_id":source.request_id(), "source_unknown":source.is_unknown_outcome()}),
        Err(TmError::DefiniteRejected {
            operation,
            xid,
            response,
            status,
            ..
        }) => serde_json::json!({
            "kind":"definite_rejected", "operation":format!("{operation:?}"), "xid":xid.as_ref().map(seata_tm::Xid::as_str),
            "status":status.map(|value|format!("{value:?}")), "status_code":status.map(GlobalStatus::to_java_v1),
            "result_code":response.result_code.to_java_v1(), "exception_code":response.transaction_exception_code.to_java_v1(),
            "message":response.msg.as_deref()}),
        Err(TmError::ProtocolFailure {
            operation,
            xid,
            may_have_effect,
            reason,
            source,
            ..
        }) => serde_json::json!({
            "kind":"protocol_failure", "operation":format!("{operation:?}"), "xid":xid.as_ref().map(seata_tm::Xid::as_str),
            "may_have_effect":may_have_effect, "reason":reason,
            "request_id":source.as_ref().and_then(|value|value.request_id()),
            "source_unknown":source.as_ref().map(|value|value.is_unknown_outcome())}),
        _ => serde_json::json!({"kind":"unexpected"}),
    }
}
/// 参数为只读原操作快照；输出全部结算和活动计数。
pub fn metrics_observation(metrics: TmOperationMetrics) -> serde_json::Value {
    serde_json::json!({"active":metrics.active,"observed":metrics.observed,"tc_rejected":metrics.tc_rejected,
        "unknown":metrics.unknown,"not_sent":metrics.not_sent,"local_rejected":metrics.local_rejected,
        "cancelled":metrics.cancelled,"protocol_errors":metrics.protocol_errors})
}
