/// 注册连接的固定角色，不能由事务消息变更。
/// 对应 Java: org.apache.seata.core.rpc.RpcContext 的连接角色职责。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum TcRole {
    /// 事务发起与结束。
    Tm,
    /// 已授权资源的分支登记、报告与锁查询。
    Rm,
}
