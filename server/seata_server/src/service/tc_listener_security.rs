/// 每次监听启动的显式传输策略，不允许握手失败切换到明文。
/// 对应 Java: org.apache.seata.core.rpc.netty.NettyServerBootstrap 的 pipeline 选择职责；TLS 策略为 Rust 扩展。
#[derive(Clone)]
pub(crate) enum TcListenerSecurity {
    Plain,
    #[cfg(feature = "tls")]
    Tls(super::tc_tls_config::TcTlsConfig),
}
