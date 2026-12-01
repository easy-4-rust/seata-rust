use crate::{TcHostError, TcServerConfig};
use seata_protocol::{v1::FrameLimits, PayloadLimits};
use seata_transport::ConnectionConfig;
use std::{net::SocketAddr, time::Duration};
/// 进程级监听、数据库和排空预算，不静默使用无界值。
/// 对应 Java: NettyServerConfig 与 Server 运维配置职责；Rust 宿主扩展。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TcHostBudgets {
    maximum_connections: usize,
    maximum_requests: usize,
    maximum_pending: usize,
    maximum_frame_bytes: usize,
    io_timeout_ms: u64,
    pub(super) shutdown_timeout_ms: u64,
    pub(super) database_connections: u32,
}
impl TcHostBudgets {
    pub(super) fn build(&self, address: SocketAddr) -> Result<TcServerConfig, TcHostError> {
        let aggregate = self
            .maximum_connections
            .checked_mul(self.maximum_pending)
            .and_then(|n| n.checked_mul(self.maximum_frame_bytes));
        if aggregate.is_none_or(|bytes| bytes > 268_435_456)
            || !(2..=64).contains(&self.database_connections)
            || !(1..=60000).contains(&self.io_timeout_ms)
            || !(1..=60000).contains(&self.shutdown_timeout_ms)
            || !(1..=1024).contains(&self.maximum_pending)
            || !(1024..=1_048_576).contains(&self.maximum_frame_bytes)
        {
            return Err(TcHostError::Invalid);
        }
        let payload = PayloadLimits::new(self.maximum_frame_bytes, 512, 1024, 16)
            .map_err(|_| TcHostError::Invalid)?;
        let frames = FrameLimits::new(
            self.maximum_frame_bytes,
            self.maximum_frame_bytes.min(32767),
            128,
            payload,
        )
        .map_err(|_| TcHostError::Invalid)?;
        let timeout = Duration::from_millis(self.io_timeout_ms);
        let connection = ConnectionConfig::new(frames, self.maximum_pending, timeout, timeout)
            .map_err(|_| TcHostError::Invalid)?;
        TcServerConfig::new_tls(
            address,
            connection,
            self.maximum_connections,
            self.maximum_requests,
            timeout,
        )
        .map_err(|_| TcHostError::Invalid)
    }
}
