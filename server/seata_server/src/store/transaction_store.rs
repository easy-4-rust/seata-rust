use crate::{BranchSession, GlobalSession, SessionCondition, StoreCommand, StoreError};
use std::future::Future;

/// 单节点 TC 的持久化边界；所有写入均持有原操作凭据和乐观版本。
/// 对应 Java: org.apache.seata.server.store.TransactionStoreManager；实现架构计划 TransactionStore。
pub trait TransactionStore: Send + Sync {
    /// 参数为唯一操作 ID 与命令；成功返回原提交版本，未知 COMMIT 必须另行协调。
    fn apply(
        &self,
        operation_id: &str,
        command: StoreCommand,
    ) -> impl Future<Output = Result<u64, StoreError>> + Send;
    /// 参数为原操作 ID；返回已提交凭据版本，缺失不表示调用从未在途。
    fn receipt(
        &self,
        operation_id: &str,
    ) -> impl Future<Output = Result<Option<u64>, StoreError>> + Send;
    /// 参数为原 XID；返回完整会话及其当前版本，缺失不推断业务结果。
    fn load_global(
        &self,
        xid: &str,
    ) -> impl Future<Output = Result<Option<(GlobalSession, u64)>, StoreError>> + Send;
    /// 参数为原 XID；返回按 branch_id 排序的有界分支集合。
    fn load_branches(
        &self,
        xid: &str,
    ) -> impl Future<Output = Result<Vec<BranchSession>, StoreError>> + Send;
    /// 参数为显式过滤条件；返回稳定排序并受限的全局会话集合。
    fn find_globals(
        &self,
        condition: &SessionCondition,
    ) -> impl Future<Output = Result<Vec<(GlobalSession, u64)>, StoreError>> + Send;
    /// 参数为最大扫描行数；返回需要 TC 恢复/超时仲裁的状态，排除终态及停止态。
    fn recover_pending(
        &self,
        limit: u32,
    ) -> impl Future<Output = Result<Vec<(GlobalSession, u64)>, StoreError>> + Send;
}
