//! 接管真实入站 socket 后仍保持原生双向请求隔离。
#![allow(clippy::unwrap_used)]
#[path = "support/session_peer.rs"]
#[allow(dead_code)]
mod peer;
use seata_protocol::transaction::{BranchRollbackRequest, BranchRollbackResponse};
use seata_protocol::{BranchStatus, BranchType, Message};
use seata_transport::TcpConnection;
use std::time::Duration;
use tokio::net::TcpListener;

#[tokio::test]
async fn accepted_socket_can_receive_a_native_client_request() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let client = TcpConnection::connect(listener.local_addr().unwrap(), peer::config(8))
        .await
        .unwrap();
    let (socket, _) = listener.accept().await.unwrap();
    let mut server = TcpConnection::accept(socket, peer::config(8)).unwrap();
    let handle = client.handle();
    let call = tokio::spawn(async move {
        handle
            .request(peer::begin("accepted"), std::time::Duration::from_secs(2))
            .await
    });
    server
        .next_request()
        .await
        .unwrap()
        .respond(
            peer::begin_result("127.0.0.1:8091:1"),
            std::time::Duration::from_secs(2),
        )
        .await
        .unwrap();
    assert!(call.await.unwrap().is_ok());
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
}

#[tokio::test]
async fn both_directions_keep_simultaneous_identical_wire_ids_separate() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut client = TcpConnection::connect(listener.local_addr().unwrap(), peer::config(8))
        .await
        .unwrap();
    let mut server =
        TcpConnection::accept(listener.accept().await.unwrap().0, peer::config(8)).unwrap();
    assert_ne!(client.handle().generation(), server.handle().generation());
    let client_handle = client.handle();
    let server_handle = server.handle();
    let call_a = tokio::spawn(async move {
        client_handle
            .request(peer::begin("both-directions"), Duration::from_secs(2))
            .await
    });
    let call_b = tokio::spawn(async move {
        server_handle
            .request(
                Message::BranchRollbackRequest(BranchRollbackRequest {
                    xid: "127.0.0.1:8091:9".into(),
                    branch_id: 91,
                    branch_type: BranchType::At,
                    resource_id: "exact-resource".into(),
                    application_data: None,
                }),
                Duration::from_secs(2),
            )
            .await
    });
    let incoming_a = server.next_request().await.unwrap();
    let incoming_b = client.next_request().await.unwrap();
    assert_eq!(incoming_a.message().id, 1);
    assert_eq!(incoming_b.message().id, 1);
    assert!(matches!(
        incoming_a.message().body,
        Some(Message::GlobalBeginRequest(_))
    ));
    assert!(matches!(
        incoming_b.message().body,
        Some(Message::BranchRollbackRequest(_))
    ));
    incoming_b
        .respond(
            Message::BranchRollbackResponse(BranchRollbackResponse {
                response: peer::success(),
                xid: Some("127.0.0.1:8091:9".into()),
                branch_id: 91,
                branch_status: BranchStatus::PhaseTwoRollbacked,
            }),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    incoming_a
        .respond(
            peer::begin_result("127.0.0.1:8091:8"),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    assert!(matches!(
        call_a.await.unwrap().unwrap().body,
        Some(Message::GlobalBeginResponse(_))
    ));
    assert!(matches!(
        call_b.await.unwrap().unwrap().body,
        Some(Message::BranchRollbackResponse(_))
    ));
    assert_eq!(client.handle().snapshot().pending, 0);
    assert_eq!(server.handle().snapshot().pending, 0);
    client.shutdown().await.unwrap();
    server.shutdown().await.unwrap();
}

#[tokio::test]
async fn accepted_peer_close_keeps_written_call_outcome_unknown() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut client = TcpConnection::connect(listener.local_addr().unwrap(), peer::config(8))
        .await
        .unwrap();
    let server =
        TcpConnection::accept(listener.accept().await.unwrap().0, peer::config(8)).unwrap();
    let handle = server.handle();
    let call = tokio::spawn(async move {
        handle
            .request(peer::begin("close-after-observed"), Duration::from_secs(2))
            .await
    });
    let _observed = client.next_request().await.unwrap();
    client.shutdown().await.unwrap();
    let failure = tokio::time::timeout(Duration::from_secs(2), call)
        .await
        .unwrap()
        .unwrap()
        .unwrap_err();
    assert!(failure.is_unknown_outcome());
    assert_eq!(server.handle().snapshot().pending, 0);
    server.shutdown().await.unwrap();
}

#[test]
fn accepted_stream_requires_runtime_before_spawning_any_tasks() {
    let (stream, _peer) = tokio::io::duplex(1024);
    assert!(TcpConnection::from_stream(stream, peer::config(8)).is_err());
}

#[tokio::test]
async fn java_merged_oneway_has_only_a_matching_merge_reply_capability() {
    use seata_protocol::{
        protocol::{MergeResultMessage, MergedWarpMessage},
        RequestType,
    };
    use tokio::net::TcpStream;
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut peer = TcpStream::connect(listener.local_addr().unwrap())
        .await
        .unwrap();
    let mut server =
        TcpConnection::accept(listener.accept().await.unwrap().0, peer::config(8)).unwrap();
    let mut frame = peer::reply(
        73,
        Message::MergedWarpMessage(MergedWarpMessage {
            msgs: vec![peer::begin("original-child")],
            msg_ids: vec![-7],
        }),
    );
    frame.message_type = RequestType::RequestOneway;
    peer::write(&mut peer, frame).await;
    server
        .next_request()
        .await
        .unwrap()
        .respond(
            Message::MergeResultMessage(MergeResultMessage {
                msgs: Some(vec![peer::begin_result("tc:original-child")]),
            }),
            Duration::from_secs(2),
        )
        .await
        .unwrap();
    let reply = peer::read(&mut peer).await;
    assert_eq!(reply.id, 73);
    assert_eq!(reply.message_type, RequestType::Response);
    assert!(matches!(reply.body, Some(Message::MergeResultMessage(_))));
    let mut frame = peer::reply(74, peer::begin("ordinary-oneway"));
    frame.message_type = RequestType::RequestOneway;
    peer::write(&mut peer, frame).await;
    assert!(server
        .next_request()
        .await
        .unwrap()
        .respond(peer::begin_result("forbidden"), Duration::from_secs(2))
        .await
        .is_err());
    server.shutdown().await.unwrap();
}

#[tokio::test]
async fn native_async_registration_can_only_reply_with_its_own_registration_family() {
    use seata_protocol::protocol::{
        RegisterRMRequest, RegisterRMResponse, RegisterTMRequest, RegisterTMResponse,
    };
    use seata_protocol::RequestType;
    use tokio::net::TcpStream;
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut socket = TcpStream::connect(listener.local_addr().unwrap())
        .await
        .unwrap();
    let mut server =
        TcpConnection::accept(listener.accept().await.unwrap().0, peer::config(8)).unwrap();
    let tm = Message::RegisterTMRequest(RegisterTMRequest {
        version: "2.1.0".into(),
        application_id: "native-go".into(),
        transaction_service_group: "interop".into(),
        extra_data: String::new(),
    });
    let rm = Message::RegisterRMRequest(RegisterRMRequest {
        version: "2.1.0".into(),
        application_id: Some("native-go".into()),
        transaction_service_group: "interop".into(),
        extra_data: None,
        resource_ids: Some("mysql://orders".into()),
    });
    for (index, (request, response)) in [
        (
            tm.clone(),
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
        (
            tm.clone(),
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: false,
                wire_version: None,
            }),
        ),
        (
            rm.clone(),
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
        (
            rm.clone(),
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: false,
                wire_version: None,
            }),
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let id = 81 + i32::try_from(index).unwrap();
        let mut frame = peer::reply(id, request);
        frame.message_type = RequestType::RequestOneway;
        peer::write(&mut socket, frame).await;
        server
            .next_request()
            .await
            .unwrap()
            .respond(response.clone(), Duration::from_secs(2))
            .await
            .unwrap();
        let reply = peer::read(&mut socket).await;
        assert_eq!(reply.id, id);
        assert_eq!(reply.message_type, RequestType::Response);
        assert_eq!(reply.body, Some(response));
    }
    for (id, request, response) in [
        (
            90,
            tm,
            Message::RegisterRMResponse(RegisterRMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
        (91, rm, peer::begin_result("wrong-family")),
    ] {
        let mut frame = peer::reply(id, request);
        frame.message_type = RequestType::RequestOneway;
        peer::write(&mut socket, frame).await;
        assert!(server
            .next_request()
            .await
            .unwrap()
            .respond(response, Duration::from_secs(2))
            .await
            .is_err());
    }
    server.shutdown().await.unwrap();
}
