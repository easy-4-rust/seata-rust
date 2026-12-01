//! 原代际路由、容量和在途替换的真实双向 TCP 验收；认证由测试宿主显式承担。
#![allow(clippy::unwrap_used)]
use seata_protocol::transaction::BranchCommitResponse;
use seata_protocol::{BranchStatus, BranchType, Message};
use seata_server::{
    BranchCallError, BranchInvoker, BranchSession, ChannelRegistryError, RecoveryDirection,
    RmChannelKey, RmChannelRegistry,
};
use seata_transport::{PoolInbound, TcpConnection};
use std::time::Duration;
use tokio::net::TcpListener;
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
#[allow(dead_code)]
mod peer;

async fn pair() -> (TcpConnection, TcpConnection) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = TcpConnection::connect(listener.local_addr().unwrap(), peer::config(8))
        .await
        .unwrap();
    let server =
        TcpConnection::accept(listener.accept().await.unwrap().0, peer::config(8)).unwrap();
    (client, server)
}
fn branch(client: Option<&str>, resource: &str, kind: BranchType) -> BranchSession {
    BranchSession::new(
        "127.0.0.1:8091:6001".into(),
        6001,
        60011,
        kind,
        BranchStatus::Registered,
    )
    .unwrap()
    .with_context(
        None,
        Some(resource.into()),
        Some("orders:60011".into()),
        client.map(str::to_owned),
        Some("registry-original".into()),
    )
    .unwrap()
}
fn reply(status: BranchStatus) -> Message {
    Message::BranchCommitResponse(BranchCommitResponse {
        response: peer::success(),
        xid: Some("127.0.0.1:8091:6001".into()),
        branch_id: 60011,
        branch_status: status,
    })
}
async fn answer(event: PoolInbound) {
    match event.message().body.as_ref().unwrap() {
        Message::BranchCommitRequest(request) => {
            assert_eq!(request.xid, "127.0.0.1:8091:6001");
            assert_eq!(request.branch_id, 60011);
            assert_eq!(request.resource_id, "resource-a");
            assert_eq!(
                request.application_data.as_deref(),
                Some("registry-original")
            );
        }
        _ => panic!("wrong routed callback"),
    }
    event
        .respond(
            reply(BranchStatus::PhaseTwoCommitted),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
}

#[tokio::test]
async fn exact_resource_type_capacity_generation_and_stale_cleanup_are_enforced() {
    let (mut client_a, server_a) = pair().await;
    let (mut client_b, server_b) = pair().await;
    let registry = RmChannelRegistry::new(1, Duration::from_secs(2)).unwrap();
    let key = RmChannelKey::new("client-a".into(), "resource-a".into(), BranchType::At).unwrap();
    registry
        .replace(key.clone(), None, server_a.handle())
        .unwrap();
    registry
        .replace(key.clone(), None, server_a.handle())
        .unwrap();
    assert_eq!(registry.registered_channels().unwrap(), 1);
    let original = branch(Some("client-a"), "resource-a", BranchType::At);
    let routed = registry.clone();
    let saved = original.clone();
    let call = tokio::spawn(async move { routed.invoke(&saved, RecoveryDirection::Commit).await });
    answer(client_a.next_request().await.unwrap()).await;
    assert_eq!(
        call.await.unwrap().unwrap(),
        BranchStatus::PhaseTwoCommitted
    );
    let before = server_a.handle().snapshot().write_attempted;
    for changed in [
        branch(Some("client-b"), "resource-a", BranchType::At),
        branch(Some("client-a"), "resource-b", BranchType::At),
        branch(Some("client-a"), "resource-a", BranchType::Tcc),
    ] {
        assert_eq!(
            registry.invoke(&changed, RecoveryDirection::Commit).await,
            Err(BranchCallError::Unavailable)
        );
    }
    assert_eq!(
        registry
            .invoke(
                &branch(None, "resource-a", BranchType::At),
                RecoveryDirection::Commit
            )
            .await,
        Err(BranchCallError::IdentityMismatch)
    );
    assert_eq!(server_a.handle().snapshot().write_attempted, before);
    let another =
        RmChannelKey::new("client-b".into(), "resource-b".into(), BranchType::At).unwrap();
    assert_eq!(
        registry.replace(another, None, server_b.handle()),
        Err(ChannelRegistryError::Capacity)
    );
    assert_eq!(
        registry.replace(key.clone(), None, server_b.handle()),
        Err(ChannelRegistryError::GenerationConflict)
    );
    assert_eq!(
        registry.replace(
            key.clone(),
            Some(server_b.handle().generation()),
            server_b.handle()
        ),
        Err(ChannelRegistryError::GenerationConflict)
    );
    registry
        .replace(
            key.clone(),
            Some(server_a.handle().generation()),
            server_b.handle(),
        )
        .unwrap();
    assert!(!registry
        .remove(&key, server_a.handle().generation())
        .unwrap());
    let routed = registry.clone();
    let saved = original.clone();
    let call = tokio::spawn(async move { routed.invoke(&saved, RecoveryDirection::Commit).await });
    answer(client_b.next_request().await.unwrap()).await;
    assert_eq!(
        call.await.unwrap().unwrap(),
        BranchStatus::PhaseTwoCommitted
    );
    assert_eq!(server_a.handle().snapshot().write_attempted, before);
    assert!(registry
        .remove(&key, server_b.handle().generation())
        .unwrap());
    assert_eq!(registry.registered_channels().unwrap(), 0);
    assert_eq!(
        registry.invoke(&original, RecoveryDirection::Commit).await,
        Err(BranchCallError::Unavailable)
    );
    server_b.handle().close();
    assert_eq!(
        registry.replace(key, None, server_b.handle()),
        Err(ChannelRegistryError::Closed)
    );
    client_a.shutdown().await.unwrap();
    server_a.shutdown().await.unwrap();
    client_b.shutdown().await.unwrap();
    server_b.shutdown().await.unwrap();
}

#[tokio::test]
async fn inflight_old_generation_and_late_reply_cannot_complete_replacement_call() {
    let (mut client_a, server_a) = raw_pair().await;
    let (mut client_b, server_b) = raw_pair().await;
    let registry = RmChannelRegistry::new(1, Duration::from_secs(2)).unwrap();
    let key = RmChannelKey::new("client-a".into(), "resource-a".into(), BranchType::At).unwrap();
    registry
        .replace(key.clone(), None, server_a.handle())
        .unwrap();
    let original = branch(Some("client-a"), "resource-a", BranchType::At);
    let routed = registry.clone();
    let saved = original.clone();
    let old_call =
        tokio::spawn(async move { routed.invoke(&saved, RecoveryDirection::Commit).await });
    let old_frame = peer::read(&mut client_a).await;
    assert_eq!(old_frame.id, 1);
    registry
        .replace(
            key.clone(),
            Some(server_a.handle().generation()),
            server_b.handle(),
        )
        .unwrap();
    peer::write(
        &mut client_a,
        peer::reply(old_frame.id, reply(BranchStatus::PhaseTwoCommitted)),
    )
    .await;
    assert_eq!(
        old_call.await.unwrap().unwrap(),
        BranchStatus::PhaseTwoCommitted
    );
    let routed = registry.clone();
    let call =
        tokio::spawn(async move { routed.invoke(&original, RecoveryDirection::Commit).await });
    let new_event = peer::read(&mut client_b).await;
    assert_eq!(new_event.id, 1);
    peer::write(
        &mut client_a,
        peer::reply(
            old_frame.id,
            reply(BranchStatus::PhaseTwoCommitFailedUnretryable),
        ),
    )
    .await;
    tokio::time::timeout(Duration::from_secs(1), async {
        while server_a.handle().snapshot().unmatched_responses != 1 {
            tokio::task::yield_now().await;
        }
    })
    .await
    .unwrap();
    assert!(!call.is_finished());
    assert_eq!(server_b.handle().snapshot().pending, 1);
    assert_eq!(server_a.handle().snapshot().unmatched_responses, 1);
    assert!(!registry
        .remove(&key, server_a.handle().generation())
        .unwrap());
    peer::write(
        &mut client_b,
        peer::reply(new_event.id, reply(BranchStatus::PhaseTwoCommitted)),
    )
    .await;
    assert_eq!(
        call.await.unwrap().unwrap(),
        BranchStatus::PhaseTwoCommitted
    );
    drop(client_a);
    server_a.shutdown().await.unwrap();
    drop(client_b);
    server_b.shutdown().await.unwrap();
}

async fn raw_pair() -> (tokio::net::TcpStream, TcpConnection) {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = tokio::net::TcpStream::connect(listener.local_addr().unwrap())
        .await
        .unwrap();
    let server =
        TcpConnection::accept(listener.accept().await.unwrap().0, peer::config(8)).unwrap();
    (client, server)
}
