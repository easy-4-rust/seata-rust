use crate::TcServiceError;
use seata_transport::ConnectionConfig;
use std::{net::SocketAddr, time::Duration};
/// TC 服务的显式连接、请求和 I/O 预算；非回环配置必须使用 TLS 专用入口。
/// 对应 Java: org.apache.seata.core.rpc.netty.NettyServerConfig 的监听与会话预算职责。
#[derive(Debug, Clone, Copy)]
pub struct TcServerConfig {
    pub(crate) tls_required: bool,
    pub(crate) advertised: SocketAddr,
    pub(crate) connection: ConnectionConfig,
    pub(crate) maximum_connections: usize,
    pub(crate) maximum_requests: usize,
    pub(crate) io_timeout: Duration,
}
impl TcServerConfig {
    /// 参数为实际回环发布地址、传输预算、连接/每连接请求上限和单次 I/O 正期限。
    pub fn new(
        advertised: SocketAddr,
        connection: ConnectionConfig,
        maximum_connections: usize,
        maximum_requests: usize,
        io_timeout: Duration,
    ) -> Result<Self, TcServiceError> {
        Self::build(
            advertised,
            connection,
            maximum_connections,
            maximum_requests,
            io_timeout,
            false,
        )
    }
    /// 参数为确定的发布地址及原预算；返回只能由 TLS 监听入口启动的配置，允许非回环地址。
    #[cfg(feature = "tls")]
    pub fn new_tls(
        advertised: SocketAddr,
        connection: ConnectionConfig,
        maximum_connections: usize,
        maximum_requests: usize,
        io_timeout: Duration,
    ) -> Result<Self, TcServiceError> {
        Self::build(
            advertised,
            connection,
            maximum_connections,
            maximum_requests,
            io_timeout,
            true,
        )
    }
    fn build(
        advertised: SocketAddr,
        connection: ConnectionConfig,
        maximum_connections: usize,
        maximum_requests: usize,
        io_timeout: Duration,
        tls_required: bool,
    ) -> Result<Self, TcServiceError> {
        if (!tls_required && !advertised.ip().is_loopback())
            || advertised.ip().is_unspecified()
            || advertised.ip().is_multicast()
            || advertised.port() == 0
            || !(1..=256).contains(&maximum_connections)
            || !(1..=65536).contains(&maximum_requests)
            || io_timeout.is_zero()
            || std::time::Instant::now().checked_add(io_timeout).is_none()
        {
            return Err(TcServiceError::Invalid);
        }
        Ok(Self {
            tls_required,
            advertised,
            connection,
            maximum_connections,
            maximum_requests,
            io_timeout,
        })
    }
}
