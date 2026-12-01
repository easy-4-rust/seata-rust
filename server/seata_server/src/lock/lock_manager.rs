use crate::StoreError;
use std::future::Future;

/// 全局行锁的有界可用性查询；取得/释放必须与原分支会话同事务执行。
/// 对应 Java: org.apache.seata.server.lock.LockManager。
pub trait LockManager: Send + Sync {
    /// 参数为原 XID、资源及 Java 锁键；返回当前是否可锁，不代替真正登记时的原子竞争。
    fn is_lockable(
        &self,
        xid: &str,
        resource_id: Option<&str>,
        lock_key: Option<&str>,
    ) -> impl Future<Output = Result<bool, StoreError>> + Send;
}
