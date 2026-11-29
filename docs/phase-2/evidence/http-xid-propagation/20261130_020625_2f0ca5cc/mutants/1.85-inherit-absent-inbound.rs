use crate::{HttpPropagationError, RootContext, TransactionContext, Xid};
use std::future::Future;

/// 框架无关的 HTTP AT 事务头适配器，调用方负责可信入口及完整头枚举。
/// 对应 Java: org.apache.seata.integration.http.TransactionPropagationInterceptor；
/// 头名来自 org.apache.seata.core.context.RootContext#KEY_XID。
#[derive(Debug)]
pub struct HttpXidPropagation;

impl HttpXidPropagation {
    /// Java HTTP 拦截器使用的原头名，不是用于日志 MDC 的 X-TX-XID。
    pub const XID_HEADER: &'static str = "TX_XID";

    /// 参数为全部原始头字段（保留重复）；返回无事务或外部参与方，错误不暴露头值。
    /// 不裁剪或解码 XID；拒绝重复、合并、非 ASCII 值及非 AT 传播模式。
    pub fn extract<'a>(
        headers: impl IntoIterator<Item = (&'a str, &'a [u8])>,
    ) -> Result<Option<TransactionContext>, HttpPropagationError> {
        let mut xid = None;
        let mut branch_seen = false;
        for (name, value) in headers {
            if name.eq_ignore_ascii_case(Self::XID_HEADER) {
                if xid.is_some() {
                    return Err(HttpPropagationError::DuplicateXid);
                }
                xid = Some(value);
            } else {
                Self::check_mode(name, value, &mut branch_seen)?;
            }
        }
        xid.map(|value| {
            let value = Self::http_value(value)?;
            Xid::parse(value.to_owned())
                .map(TransactionContext::participant)
                .map_err(|_| HttpPropagationError::InvalidXid)
        })
        .transpose()
    }

    /// 参数为可修改的完整出站头；按当前任务替换全部旧身份，无事务时删除旧身份。
    /// 返回校验结果；失败时集合不变，其他字段原字节及相对顺序不变。
    pub fn inject(headers: &mut Vec<(String, Vec<u8>)>) -> Result<(), HttpPropagationError> {
        let context = RootContext::capture();
        let replacement = context
            .as_ref()
            .map(|value| value.xid().as_str().as_bytes());
        if let Some(value) = replacement {
            Self::http_value(value)?;
        }
        let mut branch_seen = false;
        for (name, value) in headers.iter() {
            // 旧 XID 全部替换而不选取其中一个；模式错误仍须在任何修改前拒绝。
            if !name.eq_ignore_ascii_case(Self::XID_HEADER) {
                Self::check_mode(name, value, &mut branch_seen)?;
            }
        }
        headers.retain(|(name, _)| !name.eq_ignore_ascii_case(Self::XID_HEADER));
        if let Some(value) = replacement {
            headers.push((Self::XID_HEADER.to_owned(), value.to_vec()));
        }
        Ok(())
    }

    /// 参数为完整入站头和延迟业务工厂；返回业务输出或传播错误。
    /// 先校验再绑定，在作用域内构造 future；缺头清空外层身份，退出自动恢复。
    pub async fn scope<'a, F: Future>(
        headers: impl IntoIterator<Item = (&'a str, &'a [u8])>,
        business: impl FnOnce() -> F,
    ) -> Result<F::Output, HttpPropagationError> {
        let context = Self::extract(headers)?.or_else(RootContext::capture);
        Ok(RootContext::scope(context, async { business().await }).await)
    }

    fn http_value(value: &[u8]) -> Result<&str, HttpPropagationError> {
        if value.is_empty()
            || value.len() > i16::MAX as usize
            || value.first() == Some(&b' ')
            || value.last() == Some(&b' ')
            || value
                .iter()
                .any(|byte| !(b' '..=b'~').contains(byte) || *byte == b',')
        {
            return Err(HttpPropagationError::InvalidXid);
        }
        std::str::from_utf8(value).map_err(|_| HttpPropagationError::InvalidXid)
    }

    fn check_mode(
        name: &str,
        value: &[u8],
        branch_seen: &mut bool,
    ) -> Result<(), HttpPropagationError> {
        if name.eq_ignore_ascii_case("TX_LOCK") {
            return Err(HttpPropagationError::UnsupportedGlobalLock);
        }
        if name.eq_ignore_ascii_case("TX_BRANCH_TYPE") {
            if *branch_seen || value != b"AT" {
                return Err(HttpPropagationError::UnsupportedBranchType);
            }
            *branch_seen = true;
        }
        Ok(())
    }
}
