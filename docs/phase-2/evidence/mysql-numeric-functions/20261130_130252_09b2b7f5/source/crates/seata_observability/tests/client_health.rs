//! 真实 HTTP 探针必须等待原生登记，并在排空与拥有者关闭后撤销就绪。
#![cfg(feature = "client_readiness")]
#![allow(clippy::unwrap_used)]
#[path = "../../seata_client/tests/support/registration_resource.rs"]
mod registration_resource;
#[path = "../../seata_client/tests/support/mod.rs"]
mod support;
use seata_client::SeataClient;
use seata_observability::ReadinessDependency;
use seata_observability::{MetricsExporter, MetricsServerConfig, MetricsSources, ReadinessMonitor};
use seata_protocol::{protocol::RegisterTMResponse, Message};
use std::{net::SocketAddr, time::Duration};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
};
const TOKEN: &str = "health-secret-12345678901234567890";

async fn fetch(address: SocketAddr, path: &str, authorization: &str) -> String {
    let mut socket = TcpStream::connect(address).await.unwrap();
    socket
        .write_all(
            format!("GET {path} HTTP/1.1\r\nHost: localhost\r\n{authorization}\r\n").as_bytes(),
        )
        .await
        .unwrap();
    let mut response = Vec::new();
    tokio::time::timeout(Duration::from_secs(3), socket.read_to_end(&mut response))
        .await
        .unwrap()
        .unwrap();
    String::from_utf8(response).unwrap()
}
fn auth() -> String {
    format!("Authorization: Bearer {TOKEN}\r\n")
}

async fn registered_client() -> (SeataClient, tokio::net::TcpStream) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = SeataClient::builder(
        support::connection(listener.local_addr().unwrap()),
        support::identity(),
    )
    .enable_tm()
    .allow_plaintext()
    .build()
    .await
    .unwrap();
    let (mut socket, _) = listener.accept().await.unwrap();
    let registration = support::peer::read(&mut socket).await;
    support::peer::write(
        &mut socket,
        support::peer::reply(
            registration.id,
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    client.wait_ready(Duration::from_secs(2)).await.unwrap();
    (client, socket)
}

#[tokio::test]
async fn dependencies_compose_recover_and_cannot_override_drain() {
    let (client, _peer) = registered_client().await;
    let database = ReadinessDependency::new();
    let other = ReadinessDependency::new();
    let monitor = ReadinessMonitor::new(client.readiness_sampler())
        .with_dependency(database.clone())
        .with_dependency(other.clone());
    let server = exporter(MetricsSources::default().with_readiness(monitor.clone())).await;
    let address = server.local_addr();
    assert!(client.readiness().is_ready());
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    assert!(database.mark_healthy_for(Duration::from_secs(30)));
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    assert!(other.mark_healthy_for(Duration::from_secs(30)));
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    database.clone().mark_unhealthy();
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    assert!(fetch(address, "/livez", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    assert!(fetch(address, "/metrics", &auth())
        .await
        .contains("seata_client_ready 0\n"));
    assert!(database.mark_healthy_for(Duration::from_secs(30)));
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    monitor.close();
    assert!(database.mark_healthy_for(Duration::from_secs(30)));
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
}

#[tokio::test]
async fn expired_dependency_returns_503_while_client_stays_registered() {
    let (client, _peer) = registered_client().await;
    let dependency = ReadinessDependency::new();
    let monitor =
        ReadinessMonitor::new(client.readiness_sampler()).with_dependency(dependency.clone());
    let server = exporter(MetricsSources::default().with_readiness(monitor)).await;
    assert!(dependency.mark_healthy_for(Duration::from_secs(1)));
    tokio::time::sleep(Duration::from_millis(1100)).await;
    assert!(client.readiness().is_ready());
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    assert!(fetch(server.local_addr(), "/livez", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    assert!(dependency.mark_healthy_for(Duration::from_secs(30)));
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    dependency.close();
    assert!(!dependency.mark_healthy_for(Duration::from_secs(30)));
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
}
async fn exporter(sources: MetricsSources) -> MetricsExporter {
    MetricsExporter::start(
        MetricsServerConfig::new("127.0.0.1:0".parse().unwrap(), TOKEN.into()).unwrap(),
        sources,
    )
    .await
    .unwrap()
}

#[tokio::test]
async fn registration_and_irreversible_drain_control_http_readiness() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = SeataClient::builder(
        support::connection(listener.local_addr().unwrap()),
        support::identity(),
    )
    .enable_tm()
    .allow_plaintext()
    .build()
    .await
    .unwrap();
    let monitor = ReadinessMonitor::new(client.readiness_sampler());
    let server = exporter(MetricsSources::default().with_readiness(monitor.clone())).await;
    let address = server.local_addr();
    let (mut socket, _) = listener.accept().await.unwrap();
    let registration = support::peer::read(&mut socket).await;
    assert!(fetch(address, "/livez", &auth())
        .await
        .ends_with("\r\n\r\nlive\n"));
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    support::peer::write(
        &mut socket,
        support::peer::reply(
            registration.id,
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    client.wait_ready(Duration::from_secs(2)).await.unwrap();
    let response = fetch(address, "/readyz", &auth()).await;
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains("Content-Type: text/plain; charset=utf-8\r\n"));
    assert!(response.ends_with("\r\n\r\nready\n"));
    monitor.clone().close();
    monitor.close();
    assert!(client.readiness().is_ready());
    assert!(!monitor.is_accepting());
    assert!(fetch(address, "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    assert!(fetch(address, "/livez", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    let metrics = fetch(address, "/metrics", &auth()).await;
    assert!(metrics.contains("seata_client_ready 0\n"));
    assert!(metrics.contains("seata_client_accepting 0\n"));
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
    assert!(TcpStream::connect(address).await.is_err());
}

#[tokio::test]
async fn probes_authenticate_before_routing_and_missing_source_is_unready() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = SeataClient::builder(
        support::connection(listener.local_addr().unwrap()),
        support::identity(),
    )
    .enable_tm()
    .allow_plaintext()
    .build()
    .await
    .unwrap();
    let server = exporter(MetricsSources::new(
        Some(client.transaction_manager().unwrap().connection_sampler()),
        None,
    ))
    .await;
    for path in ["/livez", "/readyz", "/unknown"] {
        for header in [
            String::new(),
            "Authorization: Bearer wrong\r\n".into(),
            format!("{}{}", auth(), auth()),
        ] {
            let response = fetch(server.local_addr(), path, &header).await;
            assert!(response.starts_with("HTTP/1.1 401"));
            assert!(!response.contains(TOKEN));
            assert!(!response.contains("client-app-secret"));
        }
    }
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    assert!(fetch(server.local_addr(), "/unknown", &auth())
        .await
        .starts_with("HTTP/1.1 404"));
    assert!(!fetch(server.local_addr(), "/metrics", &auth())
        .await
        .contains("seata_client_ready"));
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
}

#[tokio::test]
async fn owner_shutdown_revokes_readiness_without_monitor_close() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = SeataClient::builder(
        support::connection(listener.local_addr().unwrap()),
        support::identity(),
    )
    .enable_tm()
    .allow_plaintext()
    .build()
    .await
    .unwrap();
    let monitor = ReadinessMonitor::new(client.readiness_sampler());
    let server = exporter(MetricsSources::default().with_readiness(monitor.clone())).await;
    let (mut socket, _) = listener.accept().await.unwrap();
    let registration = support::peer::read(&mut socket).await;
    support::peer::write(
        &mut socket,
        support::peer::reply(
            registration.id,
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    client.wait_ready(Duration::from_secs(2)).await.unwrap();
    assert!(monitor.is_ready());
    client.shutdown().await.unwrap();
    assert!(monitor.is_accepting());
    assert!(!monitor.is_ready());
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    server.shutdown().await.unwrap();
}

#[tokio::test]
async fn resource_revision_revokes_http_readiness_until_new_ack() {
    use seata_protocol::protocol::RegisterRMResponse;
    use seata_rm::ResourceCatalog;
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let (_, store) = support::journal().await;
    let catalog = ResourceCatalog::new(4, 4096).unwrap();
    let client = SeataClient::builder(
        support::connection(listener.local_addr().unwrap()),
        support::identity(),
    )
    .enable_rm(catalog.clone(), store)
    .allow_plaintext()
    .build()
    .await
    .unwrap();
    let server = exporter(
        MetricsSources::default().with_readiness(ReadinessMonitor::new(client.readiness_sampler())),
    )
    .await;
    let (mut socket, _) = listener.accept().await.unwrap();
    let registration = support::peer::read(&mut socket).await;
    support::peer::write(
        &mut socket,
        support::peer::reply(
            registration.id,
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    client.wait_ready(Duration::from_secs(2)).await.unwrap();
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    catalog
        .register(std::sync::Arc::new(
            registration_resource::RegistrationResource::new(),
        ))
        .unwrap();
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 503"));
    let registration = support::peer::read(&mut socket).await;
    assert!(
        matches!(registration.body, Some(Message::RegisterRMRequest(ref request)) if request.resource_ids.as_ref().is_some_and(|ids|ids.contains("mysql://exact-resource")))
    );
    support::peer::write(
        &mut socket,
        support::peer::reply(
            registration.id,
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    client.wait_ready(Duration::from_secs(2)).await.unwrap();
    assert!(fetch(server.local_addr(), "/readyz", &auth())
        .await
        .starts_with("HTTP/1.1 200"));
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
}
