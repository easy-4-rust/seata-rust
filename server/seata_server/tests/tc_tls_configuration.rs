//! TC TLS 配置必须有界且不泄露身份材料。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
use seata_server::{TcServerConfig, TcTlsConfig};
use std::time::Duration;
#[path = "../../../crates/seata_transport/tests/support/tls_peer.rs"]
mod tls_peer;

#[test]
fn server_tls_configuration_requires_trust_identity_and_matching_key() {
    let pki = tls_peer::Pki::new();
    let other = tls_peer::Pki::new();
    let valid = || {
        (
            vec![pki.root.clone()],
            vec![pki.server_certificate.clone()],
            pki.server_key.clone(),
        )
    };
    let (roots, chain, key) = valid();
    assert!(TcTlsConfig::new(vec![], chain.clone(), key.clone()).is_err());
    assert!(TcTlsConfig::new(roots.clone(), vec![], key.clone()).is_err());
    assert!(TcTlsConfig::new(roots.clone(), chain.clone(), vec![]).is_err());
    assert!(TcTlsConfig::new(roots.clone(), chain.clone(), other.server_key).is_err());
    assert!(TcTlsConfig::new(vec![vec![0; 65537]], chain.clone(), key.clone()).is_err());
    assert!(TcTlsConfig::new(vec![pki.root.clone(); 33], chain.clone(), key.clone()).is_err());
    assert!(TcTlsConfig::new(roots.clone(), vec![vec![0; 65537]], key.clone()).is_err());
    assert!(TcTlsConfig::new(roots.clone(), chain.clone(), vec![0; 65537]).is_err());
    assert!(TcTlsConfig::new(vec![vec![1]], chain.clone(), key.clone()).is_err());
    let config = TcTlsConfig::new(roots, chain, key).unwrap();
    assert_eq!(
        format!("{config:?}"),
        "TcTlsConfig { profile: \"TLS1.3 mutual authentication\", .. }"
    );
}

#[test]
fn remote_address_requires_explicit_tls_only_configuration() {
    let address = "192.0.2.10:8091".parse().unwrap();
    assert!(TcServerConfig::new(
        address,
        tls_peer::config(Duration::from_secs(1)),
        4,
        32,
        Duration::from_secs(1)
    )
    .is_err());
    assert!(TcServerConfig::new_tls(
        address,
        tls_peer::config(Duration::from_secs(1)),
        4,
        32,
        Duration::from_secs(1)
    )
    .is_ok());
}

#[test]
fn tls_advertised_identity_rejects_unspecified_and_multicast_addresses() {
    for address in [
        "0.0.0.0:8091",
        "[::]:8091",
        "224.0.0.1:8091",
        "[ff02::1]:8091",
    ] {
        assert!(
            TcServerConfig::new_tls(
                address.parse().unwrap(),
                tls_peer::config(Duration::from_secs(1)),
                4,
                32,
                Duration::from_secs(1)
            )
            .is_err(),
            "{address}"
        );
    }
}
