use crate::{AxumPropagationError, HttpXidHeaders};
use axum::{extract::Request, middleware::Next, response::Response};
use seata_tm::RootContext;

/// 在可信入口之后为 Axum handler 绑定原 Seata AT Participant；不授予全局结束权。
/// 对应 Java: org.apache.seata.integration.http.TransactionPropagationInterceptor。
#[derive(Debug)]
pub struct AtContextMiddleware;
impl AtContextMiddleware {
    /// 参数为原请求和后续服务；返回原响应或固定 400 传播拒绝，校验失败不消费业务请求体。
    /// 只覆盖 handler Future；spawn 和响应体后续流轮询须显式 capture/scope，不自动继承。
    pub async fn handle(request: Request, next: Next) -> Result<Response, AxumPropagationError> {
        let context = HttpXidHeaders::extract(request.headers())?;
        // next.run 的 Future 在原上下文内构造；缺头显式清空外层，取消或 panic 自动恢复。
        if context.is_none() { Ok(next.run(request).await) } else { Ok(RootContext::scope(context, async move { next.run(request).await }).await) }
    }
}
