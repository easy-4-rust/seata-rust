use std::sync::atomic::{AtomicU8, Ordering};
/// 分页查询取消守卫，未确认成功即封闭当前一次性分页序列。
/// 对应 Java: 无直接对象；Rust 原生分页取消扩展。
pub(crate) struct RbatisMySqlPageOperation<'a> {
    state: &'a AtomicU8,
    busy: u8,
    next: u8,
    complete: bool,
}
impl<'a> RbatisMySqlPageOperation<'a> {
    /// 参数为已占用状态及后继状态；返回未完成即封闭序列的守卫。
    pub(crate) fn new(state: &'a AtomicU8, busy: u8, next: u8) -> Self {
        Self {
            state,
            busy,
            next,
            complete: false,
        }
    }
    /// 无参数；仅在原占用状态未被其他调用破坏时确认成功。
    pub(crate) fn finish(&mut self) -> Result<(), rbatis::Error> {
        self.state
            .compare_exchange(self.busy, self.next, Ordering::AcqRel, Ordering::Acquire)
            .map_err(|_| rbatis::Error::from("pagination sequence invalidated"))?;
        self.complete = true;
        Ok(())
    }
}
impl Drop for RbatisMySqlPageOperation<'_> {
    fn drop(&mut self) {
        if !self.complete {
            self.state.store(255, Ordering::Release);
        }
    }
}
