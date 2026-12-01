use crate::TcServiceError;
use seata_transport::ConnectionConfig;
use std::{net::SocketAddr, time::Duration};
/// 首期回环 TC 服务的显式连接、请求和 I/O 预算，不代表远程生产 TLS 配置。
/// 对应 Java: org.apache.seata.core.rpc.netty.NettyServerConfig 的监听与会话预算职责。
#[derive(Debug, Clone, Copy)]
pub struct TcServerConfig {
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
        if !advertised.ip().is_loopback()
            || advertised.port() == 0
            || !(1..=256).contains(&maximum_connections)
            || !(1..=65536).contains(&maximum_requests)
            || io_timeout.is_zero()
            || std::time::Instant::now().checked_add(io_timeout).is_none()
        {
            return Err(TcServiceError::Invalid);
        }
        Ok(Self {
            advertised,
            connection,
            maximum_connections,
            maximum_requests,
            io_timeout,
        })
    }
}
