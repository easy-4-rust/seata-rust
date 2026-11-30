use crate::AxumPropagationError;
use http::{HeaderMap, HeaderValue};
use seata_tm::{HttpPropagationError, HttpXidPropagation, TransactionContext};

/// 原生 HeaderMap 与框架无关传播器之间的无损身份适配，不发送或重试 HTTP。
/// 对应 Java: TransactionPropagationInterceptor 的 HTTP 头接入职责。
#[derive(Debug)]
pub struct HttpXidHeaders;
impl HttpXidHeaders {
    /// 参数为全部原头值；返回无上下文或外部 Participant，歧义/非法模式在业务前拒绝。
    pub fn extract(
        headers: &HeaderMap,
    ) -> Result<Option<TransactionContext>, AxumPropagationError> {
        HttpXidPropagation::extract(
            headers.keys().filter_map(|name| headers.get(name).map(|value| (name.as_str(), value.as_bytes()))),
        )
        .map_err(Into::into)
    }
    /// 参数为实际出站原头集合；按当前任务替换所有旧身份，缺上下文时删除旧身份。
    /// 返回传播/容量结果；失败不改变字段内容，其他字段与重复值保持，不保证跨字段迭代顺序。
    pub fn inject(headers: &mut HeaderMap) -> Result<(), AxumPropagationError> {
        // 只让核心生成当前身份，不复制可能很大的无关或旧身份值；模式按原借用枚举校验。
        let mut replacement = Vec::new();
        HttpXidPropagation::inject(&mut replacement)?;
        HttpXidPropagation::extract(
            headers
                .iter()
                .filter(|(name, _)| {
                    !name
                        .as_str()
                        .eq_ignore_ascii_case(HttpXidPropagation::XID_HEADER)
                })
                .map(|(name, value)| (name.as_str(), value.as_bytes())),
        )?;
        let value = replacement
            .pop()
            .map(|(_, value)| {
                HeaderValue::from_bytes(&value)
                    .map_err(|_| AxumPropagationError::from(HttpPropagationError::InvalidXid))
            })
            .transpose()?;
        // 在任何删除前预留新字段能力；有旧身份时移除原字段本身就能提供所需槽位。
        if value.is_some() && !headers.contains_key("tx_xid") {
            headers
                .try_reserve(1)
                .map_err(|_| AxumPropagationError::HeaderCapacity)?;
        }
        headers.remove("tx_xid");
        if let Some(value) = value {
            headers.insert("tx_xid", value);
        }
        Ok(())
    }
}
