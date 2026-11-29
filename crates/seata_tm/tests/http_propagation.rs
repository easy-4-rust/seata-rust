//! HTTP 头完整性、作用域时序和出站旧身份清理。
#![allow(clippy::unwrap_used)]
use seata_tm::{
    GlobalTransactionRole, HttpPropagationError, HttpXidPropagation, RootContext,
    TransactionContext, Xid,
};
#[path = "support/tm_peer.rs"]
mod fixture;

fn participant(value: &str) -> TransactionContext {
    TransactionContext::participant(Xid::parse(value.into()).unwrap())
}
fn pairs(values: &[(&str, &str)]) -> Vec<(String, Vec<u8>)> {
    values
        .iter()
        .map(|(name, value)| (name.to_string(), value.as_bytes().to_vec()))
        .collect()
}
fn extract(values: &[(&str, &[u8])]) -> Result<Option<TransactionContext>, HttpPropagationError> {
    HttpXidPropagation::extract(values.iter().copied())
}

#[test]
fn original_java_name_exact_identity_and_participant_only() {
    assert_eq!(HttpXidPropagation::XID_HEADER, "TX_XID");
    let context = extract(&[
        ("tX_xId", b"198.18.0.1:8091:9007199254740993"),
        ("TX_BRANCH_TYPE", b"AT"),
    ])
    .unwrap()
    .unwrap();
    assert_eq!(context.xid().as_str(), "198.18.0.1:8091:9007199254740993");
    assert_eq!(context.role(), GlobalTransactionRole::Participant);
    assert!(context.deadline().is_none());
    assert!(extract(&[("X-TX-XID", b"mdc-is-not-carrier")])
        .unwrap()
        .is_none());
    let max = vec![b'x'; 32767];
    assert!(extract(&[("TX_XID", &max)]).is_ok());
    assert!(extract(&[("TX_XID", &vec![b'x'; 32768])]).is_err());
}

#[test]
fn ambiguous_invalid_and_unsupported_headers_are_rejected_without_value_disclosure() {
    for values in [
        vec![
            ("TX_XID", b"private".as_slice()),
            ("tx_xid", b"private".as_slice()),
        ],
        vec![("TX_XID", b"private,other")],
        vec![("TX_XID", b"")],
        vec![("TX_XID", b" private")],
        vec![("TX_XID", b"private ")],
        vec![("TX_XID", b"private\r\nInjected: true")],
        vec![("TX_XID", b"private\tfield")],
        vec![("TX_XID", b"private\x7f")],
        vec![("TX_XID", b"private\xff")],
        vec![("TX_BRANCH_TYPE", b"TCC")],
        vec![("TX_BRANCH_TYPE", b"at")],
        vec![("TX_BRANCH_TYPE", b"AT"), ("tx_branch_type", b"AT")],
        vec![("TX_LOCK", b"true")],
    ] {
        let error = extract(&values).unwrap_err();
        assert!(!format!("{error:?}: {error}").contains("private"));
    }
    assert_eq!(
        extract(&[("TX_XID", b"x"), ("tx_xid", b"x")]),
        Err(HttpPropagationError::DuplicateXid)
    );
}

#[tokio::test]
async fn inject_replaces_all_old_headers_clears_absent_context_and_is_atomic_on_error() {
    let mut values = pairs(&[
        ("content-type", "text/plain"),
        ("tx_xid", "old"),
        ("TX_XID", "older"),
        ("TX_BRANCH_TYPE", "AT"),
    ]);
    RootContext::scope(Some(participant("exact:9007199254740993")), async {
        HttpXidPropagation::inject(&mut values).unwrap();
    })
    .await;
    assert_eq!(
        values,
        pairs(&[
            ("content-type", "text/plain"),
            ("TX_BRANCH_TYPE", "AT"),
            ("TX_XID", "exact:9007199254740993")
        ])
    );
    HttpXidPropagation::inject(&mut values).unwrap();
    assert_eq!(
        values,
        pairs(&[("content-type", "text/plain"), ("TX_BRANCH_TYPE", "AT")])
    );
    for (xid, headers) in [
        ("opaque:身份", pairs(&[("TX_XID", "old")])),
        (
            "ascii",
            pairs(&[("TX_BRANCH_TYPE", "TCC"), ("TX_XID", "old")]),
        ),
    ] {
        let before = headers.clone();
        let mut headers = headers;
        RootContext::scope(Some(participant(xid)), async {
            assert!(HttpXidPropagation::inject(&mut headers).is_err());
        })
        .await;
        assert_eq!(headers, before);
    }
}

#[tokio::test]
async fn inbound_factory_runs_inside_scope_and_absence_clears_then_restores_outer() {
    RootContext::scope(Some(participant("outer")), async {
        let value = HttpXidPropagation::scope([("TX_XID", b"incoming".as_slice())], || {
            assert_eq!(RootContext::current().unwrap().xid().as_str(), "incoming");
            async {
                tokio::task::yield_now().await;
                assert_eq!(
                    RootContext::current().unwrap().role(),
                    GlobalTransactionRole::Participant
                );
                Err::<(), _>("business")
            }
        })
        .await
        .unwrap();
        assert_eq!(value, Err("business"));
        HttpXidPropagation::scope([], || {
            assert!(RootContext::current().is_none());
            async {
                assert!(RootContext::current().is_none());
            }
        })
        .await
        .unwrap();
        assert_eq!(RootContext::current().unwrap().xid().as_str(), "outer");
        let mut called = false;
        assert!(HttpXidPropagation::scope([("TX_XID", b"".as_slice())], || {
            called = true;
            async {}
        })
        .await
        .is_err());
        assert!(!called);
    })
    .await;
    assert!(RootContext::current().is_none());
}

#[tokio::test]
async fn interleaving_cancellation_and_panic_do_not_leak_request_context() {
    let barrier = std::sync::Arc::new(tokio::sync::Barrier::new(2));
    let run = |id: &'static str| {
        let barrier = barrier.clone();
        async move {
            HttpXidPropagation::scope([("TX_XID", id.as_bytes())], || async {
                barrier.wait().await;
                tokio::task::yield_now().await;
                assert_eq!(RootContext::current().unwrap().xid().as_str(), id);
                tokio::spawn(async {
                    assert!(RootContext::current().is_none());
                })
                .await
                .unwrap();
            })
            .await
            .unwrap();
        }
    };
    tokio::join!(run("left"), run("right"));
    let (ready, observed) = tokio::sync::oneshot::channel();
    let task = tokio::spawn(HttpXidPropagation::scope(
        [("TX_XID", b"cancel".as_slice())],
        || async {
            ready.send(()).unwrap();
            std::future::pending::<()>().await;
        },
    ));
    observed.await.unwrap();
    task.abort();
    assert!(task.await.unwrap_err().is_cancelled());
    let task = tokio::spawn(HttpXidPropagation::scope(
        [("TX_XID", b"panic".as_slice())],
        || {
            assert_eq!(RootContext::current().unwrap().xid().as_str(), "panic");
            panic!("factory panic");
            #[allow(unreachable_code)]
            async {}
        },
    ));
    assert!(task.await.unwrap_err().is_panic());
    assert!(RootContext::current().is_none());
}

#[tokio::test]
async fn launcher_crossing_http_loses_end_authority_without_extra_begin_or_end_frames() {
    use fixture::{begin, config, end_response, manager, peer, registered};
    use seata_protocol::{GlobalStatus, Message};
    use seata_tm::TransactionCompletion;
    use std::time::Duration;
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let tm = manager(listener.local_addr().unwrap(), Duration::from_secs(2));
    let server = tokio::spawn(async move {
        let mut socket = registered(&listener).await;
        begin(&mut socket, Some("tc:9007199254740993")).await;
        let request = peer::read(&mut socket).await;
        match request.body {
            Some(Message::GlobalRollbackRequest(value)) => {
                assert_eq!(value.xid.as_deref(), Some("tc:9007199254740993"))
            }
            other => panic!("unexpected participant traffic: {other:?}"),
        }
        peer::write(
            &mut socket,
            peer::reply(
                request.id,
                end_response(false, GlobalStatus::Rollbacked, peer::success()),
            ),
        )
        .await;
        peer::eof(&mut socket).await;
    });
    let mut launcher = tm.begin(&config()).await.unwrap();
    launcher
        .scope(|| async {
            let mut headers = pairs(&[("TX_XID", "stale")]);
            HttpXidPropagation::inject(&mut headers).unwrap();
            HttpXidPropagation::scope(
                headers
                    .iter()
                    .map(|(name, value)| (name.as_str(), value.as_slice())),
                || async {
                    assert!(tm.begin(&config()).await.is_err());
                    let joined = tm
                        .execute(config(), || async { Ok::<_, ()>(()) })
                        .await
                        .unwrap();
                    assert!(matches!(
                        joined.completion(),
                        TransactionCompletion::Participant(_)
                    ));
                    let mut participant =
                        tm.participant(RootContext::current().unwrap().xid().clone());
                    assert_eq!(participant.role(), GlobalTransactionRole::Participant);
                    assert!(participant.begin_response().is_none());
                    assert!(matches!(
                        participant.commit().await.unwrap(),
                        TransactionCompletion::Participant(_)
                    ));
                    assert!(matches!(
                        participant.rollback().await.unwrap(),
                        TransactionCompletion::Participant(_)
                    ));
                },
            )
            .await
            .unwrap();
            assert_eq!(
                RootContext::current().unwrap().role(),
                GlobalTransactionRole::Launcher
            );
        })
        .await;
    launcher.rollback().await.unwrap();
    tm.shutdown().await.unwrap();
    server.await.unwrap();
}
