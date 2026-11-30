/// 宿主显式选择的事务资源模式；缺省沿用 AT，不隐式选择业务 TCC 实现。
/// 对应 Java: org.apache.seata.core.model.BranchType（Rust 宿主配置扩展）。
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
#[non_exhaustive]
pub enum HostTransactionMode {
    /// 原 AT 数据源与 Undo 绑定。
    #[default]
    At,
    /// 原生 XA 两阶段资源，必须显式启用宿主 xa 功能。
    Xa,
    /// 显式绑定真实业务动作的 TCC 模式，只由嵌入式 TCC 启动入口接收。
    Tcc,
}
