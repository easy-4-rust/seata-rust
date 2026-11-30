use seata_tcc::{BusinessActionContext, TccBusinessAction, TccError, TccTransaction};
use std::{
    future::Future,
    pin::Pin,
    sync::atomic::{AtomicUsize, Ordering},
};

/// 若静态加载或部署检查误调用业务则记录并拒绝，供零 I/O 门禁独立断言。
/// 对应 Java: 无直接对象；TCCResource 初始化边界的测试业务哨兵。
#[derive(Debug, Default)]
pub struct TccTrapAction {
    calls: AtomicUsize,
}
impl TccTrapAction {
    /// 无参数；返回实际业务入口调用次数，不授予事务权限。
    pub fn calls(&self) -> usize {
        self.calls.load(Ordering::SeqCst)
    }
    fn invoked(&self) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + '_>> {
        self.calls.fetch_add(1, Ordering::SeqCst);
        Box::pin(async { Err(TccError::Business) })
    }
}
impl TccBusinessAction for TccTrapAction {
    fn try_action<'a>(
        &'a self,
        _: &'a BusinessActionContext,
        _: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        self.invoked()
    }
    fn confirm<'a>(
        &'a self,
        _: &'a BusinessActionContext,
        _: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        self.invoked()
    }
    fn cancel<'a>(
        &'a self,
        _: &'a BusinessActionContext,
        _: &'a mut dyn TccTransaction,
    ) -> Pin<Box<dyn Future<Output = Result<bool, TccError>> + Send + 'a>> {
        self.invoked()
    }
}
