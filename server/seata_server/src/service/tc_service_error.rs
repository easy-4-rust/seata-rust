use crate::StoreError;
/// TC 请求处理的明确拒绝与未知边界；不回显凭据、载荷和数据库错误文本。
/// 对应 Java: org.apache.seata.core.exception.TransactionException 的协调器请求职责。
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
pub enum TcServiceError {
    /// 输入或配置不满足首期服务约束。
    #[error("invalid TC service input")]
    Invalid,
    /// 注册角色、资源或原事务归属不被允许。
    #[error("TC request denied")]
    Denied,
    /// 原会话/分支不存在。
    #[error("TC session missing")]
    Missing,
    /// 原阶段或版本与请求冲突。
    #[error("TC decision conflict")]
    Conflict,
    /// 当前服务尚未实现该请求。
    #[error("TC request unsupported")]
    Unsupported,
    /// 原请求可能生效；必须关闭通道而非返回明确失败。
    #[error("TC outcome unknown; inspect original transaction")]
    Unknown,
    /// 保留原元数据持久化错误分类。
    #[error(transparent)]
    Store(#[from] StoreError),
}
