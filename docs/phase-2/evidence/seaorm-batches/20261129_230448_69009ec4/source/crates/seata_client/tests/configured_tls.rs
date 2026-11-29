//! 配置入口的真实双向 TLS，以及资产不一致/错误身份的失败清理。
#![cfg(all(feature = "config", feature = "tls"))]
#![allow(clippy::unwrap_used)]
mod support;
#[path = "../../seata_transport/tests/support/tls_peer.rs"]
mod tls_peer;
use seata_client::ClientConfig;
use seata_protocol::protocol::{RegisterRMResponse, RegisterTMResponse};
use seata_protocol::Message;
use seata_rm::{FileBranchStore, ResourceCatalog};
use serde_json::{json, Value};
use std::time::Duration;
use tokio::net::TcpListener;

fn document(listener: &TcpListener) -> Value {
    let mut value: Value = serde_json::from_str(include_str!("data/client_config.json")).unwrap();
    value["network"]["endpoint"] = json!(listener.local_addr().unwrap().to_string());
    value["transport"] = json!("mutual_tls");
    value
}
fn parse(value: &Value) -> ClientConfig {
    ClientConfig::from_json(&serde_json::to_vec(value).unwrap()).unwrap()
}

#[tokio::test]
async fn configured_tls_waits_for_both_roles_using_one_client_identity() {
    let pki = tls_peer::Pki::new();
    let tls = pki.client("seata.example.test");
    let binding = *tls.peer_trust_binding();
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let (path, store) = support::journal().await;
    let start = tokio::spawn(
        parse(&document(&listener))
            .builder()
            .resources(ResourceCatalog::new(4, 4096).unwrap(), store)
            .transport_tls(tls)
            .registration_extra_data("credential-secret".into())
            .start(),
    );
    let acceptor = pki.acceptor();
    let mut roles = (false, false);
    let mut streams = Vec::new();
    for _ in 0..2 {
        let (socket, _) = listener.accept().await.unwrap();
        let mut stream = acceptor.accept(socket).await.unwrap();
        assert_eq!(
            stream.get_ref().1.peer_certificates().unwrap()[0].as_ref(),
            pki.client_certificate
        );
        let frame = tls_peer::read(&mut stream).await;
        let response = match frame.body.unwrap() {
            Message::RegisterTMRequest(r) => {
                assert!(!roles.0);
                roles.0 = true;
                assert_eq!(r.extra_data, "credential-secret");
                Message::RegisterTMResponse(RegisterTMResponse {
                    identified: true,
                    wire_version: None,
                })
            }
            Message::RegisterRMRequest(r) => {
                assert!(!roles.1);
                roles.1 = true;
                assert_eq!(r.extra_data.as_deref(), Some("credential-secret"));
                Message::RegisterRMResponse(RegisterRMResponse {
                    identified: true,
                    wire_version: None,
                })
            }
            other => panic!("unexpected configured TLS message: {other:?}"),
        };
        tls_peer::write(&mut stream, support::peer::reply(frame.id, response)).await;
        streams.push(stream);
    }
    let client = start.await.unwrap().unwrap();
    assert_eq!(roles, (true, true));
    assert!(client.readiness().is_ready());
    assert_eq!(
        client.transaction_manager().unwrap().peer_trust_binding(),
        Some(&binding)
    );
    client.shutdown().await.unwrap();
    drop(streams);
    drop(
        FileBranchStore::open(path.clone(), support::options())
            .await
            .unwrap(),
    );
    std::fs::remove_file(path).unwrap();
}

#[tokio::test]
async fn conflicting_tls_assets_never_dial_and_wrong_peer_never_becomes_ready() {
    let pki = tls_peer::Pki::new();
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut doc = document(&listener);
    doc["roles"] = json!("tm");
    doc["transport"] = json!("plaintext");
    assert!(parse(&doc)
        .builder()
        .transport_tls(pki.client("seata.example.test"))
        .start()
        .await
        .is_err());
    assert!(
        tokio::time::timeout(Duration::from_millis(30), listener.accept())
            .await
            .is_err()
    );
    doc["transport"] = json!("mutual_tls");
    doc["startup_timeout_ms"] = json!(150);
    let start = tokio::spawn(
        parse(&doc)
            .builder()
            .transport_tls(pki.client("wrong.example.test"))
            .start(),
    );
    let (socket, _) = listener.accept().await.unwrap();
    assert!(pki.acceptor().accept(socket).await.is_err());
    let error = start.await.unwrap().unwrap_err();
    assert!(error.readiness_error().is_some());
    assert!(error.shutdown_error().is_none());
}
