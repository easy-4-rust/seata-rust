use crate::TcServiceError;
use std::{fmt, sync::Arc};
use tokio_rustls::{
    rustls::{
        self,
        pki_types::{CertificateDer, PrivateKeyDer},
        RootCertStore, ServerConfig,
    },
    TlsAcceptor,
};

/// 有界的 TC TLS 1.3 双向认证配置，不提供匿名验证或明文回退。
/// 对应 Java: org.apache.seata.core.rpc.netty.NettyServerBootstrap 的入站 pipeline 职责；强制 mTLS 为 Rust 扩展。
#[derive(Clone)]
pub struct TcTlsConfig {
    acceptor: TlsAcceptor,
}
impl TcTlsConfig {
    /// 参数为客户端 DER 信任根、服务端 DER 链及私钥；返回强制客户端证书的共享配置。
    /// 根/链各最多 32 项、每项最多 64 KiB，总输入最多 1 MiB；私钥最多 64 KiB。
    pub fn new(
        roots_der: Vec<Vec<u8>>,
        chain_der: Vec<Vec<u8>>,
        key_der: Vec<u8>,
    ) -> Result<Self, TcServiceError> {
        let bounded = |chain: &[Vec<u8>]| {
            !chain.is_empty()
                && chain.len() <= 32
                && chain
                    .iter()
                    .all(|cert| !cert.is_empty() && cert.len() <= 65536)
        };
        if !bounded(&roots_der)
            || !bounded(&chain_der)
            || key_der.is_empty()
            || key_der.len() > 65536
        {
            return Err(TcServiceError::Invalid);
        }
        if roots_der
            .iter()
            .chain(&chain_der)
            .map(Vec::len)
            .sum::<usize>()
            + key_der.len()
            > 1_048_576
        {
            return Err(TcServiceError::Invalid);
        }
        let mut roots = RootCertStore::empty();
        for cert in roots_der {
            roots
                .add(CertificateDer::from(cert))
                .map_err(|_| TcServiceError::Invalid)?;
        }
        let provider = Arc::new(rustls::crypto::ring::default_provider());
        let verifier = rustls::server::WebPkiClientVerifier::builder_with_provider(
            Arc::new(roots),
            provider.clone(),
        )
        .build()
        .map_err(|_| TcServiceError::Invalid)?;
        let key = PrivateKeyDer::try_from(key_der).map_err(|_| TcServiceError::Invalid)?;
        let mut config = ServerConfig::builder_with_provider(provider)
            .with_protocol_versions(&[&rustls::version::TLS13])
            .map_err(|_| TcServiceError::Invalid)?
            .with_client_cert_verifier(verifier)
            .with_single_cert(
                chain_der.into_iter().map(CertificateDer::from).collect(),
                key,
            )
            .map_err(|_| TcServiceError::Invalid)?;
        // 每个连接重新验证客户端证书，不以会话缓存或票据绕过完整握手。
        config.session_storage = Arc::new(rustls::server::NoServerSessionStorage {});
        config.send_tls13_tickets = 0;
        Ok(Self {
            acceptor: TlsAcceptor::from(Arc::new(config)),
        })
    }
    /// 参数为原 TCP 流及原绝对期限；失败只给静态拒绝，不暴露证书/密钥或 TLS 错误正文。
    pub(crate) async fn accept(
        &self,
        stream: tokio::net::TcpStream,
        deadline: tokio::time::Instant,
    ) -> Result<tokio_rustls::server::TlsStream<tokio::net::TcpStream>, TcServiceError> {
        tokio::time::timeout_at(deadline, self.acceptor.accept(stream))
            .await
            .map_err(|_| TcServiceError::Denied)?
            .map_err(|_| TcServiceError::Denied)
    }
}
impl fmt::Debug for TcTlsConfig {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("TcTlsConfig")
            .field("profile", &"TLS1.3 mutual authentication")
            .finish_non_exhaustive()
    }
}
