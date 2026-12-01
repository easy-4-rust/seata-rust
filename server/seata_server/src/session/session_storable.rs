use crate::StoreError;
use serde_json::{Map, Value};

/// 可持久化的完整会话身份及编码边界。
/// 对应 Java: org.apache.seata.server.store.SessionStorable。
pub(crate) trait SessionStorable {
    /// 无参数；校验完整会话字段，返回明确输入错误。
    fn validate(&self) -> Result<(), StoreError>;
}

/// 参数为可空文本和字符上限；返回长度校验结果，保留空串与 NULL 的区别。
pub(crate) fn text(value: &Option<String>, limit: usize) -> Result<(), StoreError> {
    if value.as_ref().is_some_and(|v| v.chars().count() > limit) {
        return Err(StoreError::Invalid);
    }
    Ok(())
}
/// 参数为 JSON 值；返回对象字段，拒绝其他载荷类型。
pub(crate) fn object(value: Value) -> Result<Map<String, Value>, StoreError> {
    value.as_object().cloned().ok_or(StoreError::Invalid)
}
/// 参数为剩余字段和键；移除并返回必填整数，拒绝缺失或错误类型。
pub(crate) fn integer(values: &mut Map<String, Value>, key: &str) -> Result<i64, StoreError> {
    values
        .remove(key)
        .and_then(|v| v.as_i64())
        .ok_or(StoreError::Invalid)
}
/// 参数为剩余字段和键；移除并返回必填字符串，不进行隐式类型转换。
pub(crate) fn required(values: &mut Map<String, Value>, key: &str) -> Result<String, StoreError> {
    values
        .remove(key)
        .and_then(|v| v.as_str().map(str::to_owned))
        .ok_or(StoreError::Invalid)
}
/// 参数为剩余字段和键；返回可空字符串，拒绝非字符串且非 NULL 的值。
pub(crate) fn optional(
    values: &mut Map<String, Value>,
    key: &str,
) -> Result<Option<String>, StoreError> {
    match values.remove(key) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(v)) => Ok(Some(v)),
        _ => Err(StoreError::Invalid),
    }
}
