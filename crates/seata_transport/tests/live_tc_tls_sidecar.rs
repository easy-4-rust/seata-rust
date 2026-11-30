//! 原 TC 回环前端的真实 Linux mTLS 测试进程，不作为生产发布品。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
#[path = "support/tc_tls_sidecar.rs"]
mod sidecar;
#[path = "support/tcc_report_fault.rs"]
mod tcc_report_fault;

#[tokio::test]
#[ignore = "owned Linux TC TLS controller supplies material, output and stop file"]
async fn owned_tc_tls_sidecar() {
    sidecar::TcTlsSidecar::run().await;
}

#[tokio::test]
#[ignore = "owned controller checks the real server rejects absent client identity"]
async fn anonymous_tls_probe() {
    use std::{path::PathBuf, sync::Arc, time::Duration};
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    use tokio_rustls::{
        rustls::{
            self,
            pki_types::{CertificateDer, ServerName},
            ClientConfig, RootCertStore,
        },
        TlsConnector,
    };
    let material = PathBuf::from(std::env::var("SEATA_TLS_MATERIAL").unwrap());
    let mut roots = RootCertStore::empty();
    roots
        .add(CertificateDer::from(
            std::fs::read(material.join("root.der")).unwrap(),
        ))
        .unwrap();
    let config =
        ClientConfig::builder_with_provider(Arc::new(rustls::crypto::ring::default_provider()))
            .with_protocol_versions(&[&rustls::version::TLS13])
            .unwrap()
            .with_root_certificates(roots)
            .with_no_client_auth();
    let socket = tokio::net::TcpStream::connect(std::env::var("SEATA_TLS_ENDPOINT").unwrap())
        .await
        .unwrap();
    if let Ok(Ok(mut stream)) = tokio::time::timeout(
        Duration::from_secs(5),
        TlsConnector::from(Arc::new(config))
            .connect(ServerName::try_from("seata.example.test").unwrap(), socket),
    )
    .await
    {
        let _ = stream.write_all(b"no-client-identity").await;
        let mut byte = [0_u8; 1];
        assert!(
            !matches!(tokio::time::timeout(Duration::from_secs(5), stream.read(&mut byte)).await, Ok(Ok(n)) if n > 0)
        );
    }
}
