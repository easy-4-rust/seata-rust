/// RM 通道路由的输入、容量和代际冲突；不回显资源、身份或连接凭据。
/// 对应 Java: org.apache.seata.common.exception.FrameworkException 的通道注册职责。
#[derive(Debug, Clone, Copy, PartialEq, Eq, thiserror::Error)]
pub enum ChannelRegistryError {
    /// 输入缺少原身份或超出有界配置。
    #[error("invalid coordinator channel registration")]
    Invalid,
    /// 通道目录已达到显式容量。
    #[error("coordinator channel registry capacity exhausted")]
    Capacity,
    /// 原代际不匹配，禁止覆盖或删除另一个连接的路由。
    #[error("coordinator channel generation conflict")]
    GenerationConflict,
    /// 调用者提供的连接已永久关闭。
    #[error("coordinator channel is closed")]
    Closed,
    /// 目录状态不可用，不能猜测仍有旧路由可用。
    #[error("coordinator channel registry unavailable")]
    Unavailable,
}
