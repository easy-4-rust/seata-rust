//! 就绪必须依据原生登记与资源修订，不能把 TCP 建连当作业务就绪。
#![allow(clippy::unwrap_used)]
mod support;
use seata_client::{ClientReadinessError, SeataClient};
use seata_protocol::protocol::RegisterTMResponse;
use seata_protocol::Message;
use std::time::Duration;
use tokio::net::TcpListener;
#[path = "support/registration_resource.rs"]
mod registration_resource;

#[tokio::test]
async fn raw_connection_is_not_ready_until_native_registration_is_acknowledged() {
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
    let sampler = client.readiness_sampler();
    let (mut socket, _) = listener.accept().await.unwrap();
    let frame = support::peer::read(&mut socket).await;
    assert!(!client.readiness().is_ready());
    assert_eq!(sampler.snapshot().tm_ready_connections(), Some(0));
    let error = client
        .wait_ready(Duration::from_millis(20))
        .await
        .unwrap_err();
    assert!(matches!(error, ClientReadinessError::TimedOut { .. }));
    support::peer::write(
        &mut socket,
        support::peer::reply(
            frame.id,
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    assert!(client
        .wait_ready(Duration::from_secs(2))
        .await
        .unwrap()
        .is_ready());
    client.shutdown().await.unwrap();
    assert!(sampler.snapshot().is_closed());
    assert!(!sampler.snapshot().is_ready());
}

#[tokio::test]
async fn invalid_wait_budget_is_rejected_and_cancelling_wait_keeps_owner_alive() {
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
    for timeout in [Duration::ZERO, Duration::MAX] {
        assert!(matches!(
            client.wait_ready(timeout).await,
            Err(ClientReadinessError::InvalidTimeout)
        ));
    }
    assert!(tokio::time::timeout(
        Duration::from_millis(10),
        client.wait_ready(Duration::from_secs(1))
    )
    .await
    .is_err());
    assert!(!client.readiness().is_closed());
    client.shutdown().await.unwrap();
}

#[tokio::test]
async fn expired_observation_cannot_publish_a_late_ready_generation() {
    use std::future::Future;
    use std::task::Poll;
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
    let frame = support::peer::read(&mut socket).await;
    tokio::time::pause();
    let mut wait = Box::pin(client.wait_ready(Duration::from_millis(20)));
    std::future::poll_fn(|context| match wait.as_mut().poll(context) {
        Poll::Pending => Poll::Ready(()),
        Poll::Ready(_) => panic!("unacknowledged registration became ready"),
    })
    .await;
    support::peer::write(
        &mut socket,
        support::peer::reply(
            frame.id,
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    while !client.readiness().is_ready() {
        tokio::task::yield_now().await;
    }
    tokio::time::advance(Duration::from_millis(21)).await;
    assert!(matches!(wait.await, Err(ClientReadinessError::TimedOut { last }) if last.is_ready()));
    client.shutdown().await.unwrap();
}

#[tokio::test]
async fn resource_revision_invalidates_rm_readiness_until_new_registration_ack() {
    use seata_protocol::protocol::RegisterRMResponse;
    use seata_rm::{FileBranchStore, ResourceCatalog};
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let (path, store) = support::journal().await;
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
    let sampler = client.readiness_sampler();
    let (mut socket, _) = listener.accept().await.unwrap();
    let frame = support::peer::read(&mut socket).await;
    support::peer::write(
        &mut socket,
        support::peer::reply(
            frame.id,
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    sampler.wait_ready(Duration::from_secs(2)).await.unwrap();
    catalog
        .register(std::sync::Arc::new(
            registration_resource::RegistrationResource::new(),
        ))
        .unwrap();
    assert!(!sampler.snapshot().is_ready());
    let frame = support::peer::read(&mut socket).await;
    assert!(
        matches!(frame.body,Some(Message::RegisterRMRequest(ref r)) if r.resource_ids.as_ref().is_some_and(|ids|ids.contains("mysql://exact-resource")))
    );
    support::peer::write(
        &mut socket,
        support::peer::reply(
            frame.id,
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    assert!(sampler
        .wait_ready(Duration::from_secs(2))
        .await
        .unwrap()
        .is_ready());
    client.shutdown().await.unwrap();
    assert!(sampler.snapshot().is_closed());
    drop(
        FileBranchStore::open(path.clone(), support::options())
            .await
            .unwrap(),
    );
    std::fs::remove_file(path).unwrap();
}
