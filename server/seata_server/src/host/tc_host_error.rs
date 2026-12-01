/// 进程宿主的脱敏静态错误，不包含配置、路径、SQL 或秘密。
/// 对应 Java: Server 启动失败分类职责；Rust 进程扩展。
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum TcHostError {
    /// 配置、命令或输入不满足显式约束。
    #[error("invalid TC host configuration or command")]
    Invalid,
    /// 本地文件或输出不可用。
    #[error("TC host local I/O failed")]
    Io,
    /// 数据库连接或操作失败，须核对原现场。
    #[error("TC host database operation failed")]
    Database,
    /// 数据库不是受支持的宿主版本或非空初始化现场。
    #[error("TC host schema admission rejected")]
    Schema,
    /// 监听、后台任务或控制源失败。
    #[error("TC host runtime failed")]
    Runtime,
    /// 排空超时，已取消拥有的任务但不证明业务结果。
    #[error("TC host shutdown deadline exceeded")]
    Shutdown,
}
