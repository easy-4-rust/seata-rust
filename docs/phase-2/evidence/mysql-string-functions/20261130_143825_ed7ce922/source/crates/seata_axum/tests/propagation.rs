//! 实际 Router 的入站隔离和原生 HeaderMap 适配，不以合成事务替代数据库联试。
#![allow(clippy::unwrap_used)]
use axum::{
    body::{to_bytes, Body},
    http::{HeaderMap, HeaderValue, Request, StatusCode},
    middleware,
    routing::get,
    Router,
};
use seata_axum::{AtContextMiddleware, HttpXidHeaders};
use seata_tm::{GlobalTransactionRole, RootContext, TransactionContext, Xid};
use std::{
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    time::Duration,
};
use tower::ServiceExt;

fn participant(xid: &str) -> TransactionContext {
    TransactionContext::participant(Xid::parse(xid.to_owned()).unwrap())
}
async fn context() -> String {
    tokio::task::yield_now().await;
    match RootContext::current() {
        Some(context) => {
            assert_eq!(context.role(), GlobalTransactionRole::Participant);
            assert!(context.deadline().is_none());
            context.xid().as_str().to_owned()
        }
        None => "none".to_owned(),
    }
}
fn app() -> Router {
    Router::new()
        .route("/", get(context))
        .layer(middleware::from_fn(AtContextMiddleware::handle))
}

#[tokio::test]
async fn inbound_identity_is_participant_and_missing_header_clears_parent() {
    RootContext::scope(Some(participant("tc:outer")), async {
        for (header, expected) in [(Some("tc:incoming"), "tc:incoming"), (None, "none")] {
            let mut request = Request::builder().uri("/");
            if let Some(value) = header {
                request = request.header("TX_XID", value);
            }
            let response = app()
                .oneshot(request.body(Body::empty()).unwrap())
                .await
                .unwrap();
            assert_eq!(response.status(), StatusCode::OK);
            assert_eq!(
                to_bytes(response.into_body(), 1024).await.unwrap(),
                expected
            );
            assert_eq!(RootContext::current().unwrap().xid().as_str(), "tc:outer");
        }
    })
    .await;
    assert!(RootContext::current().is_none());
}

#[tokio::test]
async fn duplicate_identity_is_rejected_before_business_and_without_echo() {
    let app = Router::new()
        .route(
            "/",
            get(|| async {
                panic!("rejected request reached business");
                #[allow(unreachable_code)]
                "never"
            }),
        )
        .layer(middleware::from_fn(AtContextMiddleware::handle));
    let mut request = Request::builder().uri("/").body(Body::empty()).unwrap();
    request
        .headers_mut()
        .append("tx_xid", HeaderValue::from_static("PRIVATE:first"));
    request
        .headers_mut()
        .append("tx_xid", HeaderValue::from_static("PRIVATE:second"));
    let response = app.oneshot(request).await.unwrap();
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    let body = to_bytes(response.into_body(), 1024).await.unwrap();
    assert!(!String::from_utf8_lossy(&body).contains("PRIVATE"));
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&body).unwrap()["error"],
        "duplicate_transaction_identity"
    );
}

#[tokio::test]
async fn outbound_replaces_all_old_values_and_preserves_other_duplicates() {
    let mut headers = HeaderMap::new();
    headers.append("tx_xid", HeaderValue::from_static("stale:one"));
    headers.append("tx_xid", HeaderValue::from_static("stale:two"));
    headers.append(
        "x-private",
        HeaderValue::from_bytes(b"\xfforiginal").unwrap(),
    );
    headers.append("x-private", HeaderValue::from_static("second"));
    let expected = headers
        .get_all("x-private")
        .iter()
        .cloned()
        .collect::<Vec<_>>();
    RootContext::scope(Some(participant("tc:current")), async {
        HttpXidHeaders::inject(&mut headers).unwrap();
    })
    .await;
    assert_eq!(headers.get_all("tx_xid").iter().count(), 1);
    assert_eq!(headers["tx_xid"], "tc:current");
    assert_eq!(
        headers
            .get_all("x-private")
            .iter()
            .cloned()
            .collect::<Vec<_>>(),
        expected
    );
    HttpXidHeaders::inject(&mut headers).unwrap();
    assert!(!headers.contains_key("tx_xid"));
    headers.insert("tx_lock", HeaderValue::from_static("true"));
    let before = headers.clone();
    assert!(HttpXidHeaders::inject(&mut headers).is_err());
    assert_eq!(headers, before);
}

#[tokio::test]
async fn invalid_modes_and_values_do_not_consume_body_or_invoke_business() {
    use axum::{body::Bytes, routing::post};
    let consumed = Arc::new(AtomicBool::new(false));
    let invoked = Arc::new(AtomicBool::new(false));
    let business = invoked.clone();
    let router = Router::new()
        .route(
            "/",
            post(move |_body: Bytes| {
                let business = business.clone();
                async move {
                    business.store(true, Ordering::SeqCst);
                    "ok"
                }
            }),
        )
        .layer(middleware::from_fn(AtContextMiddleware::handle));
    let invalid: Vec<Vec<(&str, &[u8])>> = vec![
        vec![("tx_xid", b"private:one,private:two")],
        vec![("tx_xid", b"")],
        vec![("tx_xid", b" private:one")],
        vec![("tx_xid", b"\xffprivate")],
        vec![("tx_branch_type", b"TCC")],
        vec![("tx_branch_type", b"AT"), ("tx_branch_type", b"AT")],
        vec![("tx_lock", b"true")],
    ];
    for fields in invalid {
        let polled = consumed.clone();
        let body = Body::from_stream(futures_util::stream::once(async move {
            polled.store(true, Ordering::SeqCst);
            Ok::<_, std::io::Error>(Bytes::from_static(b"private body"))
        }));
        let mut request = Request::builder()
            .method("POST")
            .uri("/")
            .body(body)
            .unwrap();
        for (name, value) in fields {
            request.headers_mut().append(
                http::HeaderName::from_bytes(name.as_bytes()).unwrap(),
                HeaderValue::from_bytes(value).unwrap(),
            );
        }
        let response = router.clone().oneshot(request).await.unwrap();
        assert_eq!(response.status(), StatusCode::BAD_REQUEST);
        let raw = to_bytes(response.into_body(), 1024).await.unwrap();
        assert!(!String::from_utf8_lossy(&raw).contains("private"));
        assert!(!consumed.load(Ordering::SeqCst));
        assert!(!invoked.load(Ordering::SeqCst));
    }
    let response = router
        .oneshot(
            Request::builder()
                .method("POST")
                .uri("/")
                .header("TX_BRANCH_TYPE", "AT")
                .body(Body::from("valid"))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::OK);
    assert!(invoked.load(Ordering::SeqCst));
}

#[tokio::test]
async fn concurrent_requests_keep_distinct_identity_across_await() {
    let barrier = Arc::new(tokio::sync::Barrier::new(24));
    let router = Router::new()
        .route(
            "/",
            get(move || {
                let barrier = barrier.clone();
                async move {
                    let before = RootContext::current();
                    barrier.wait().await;
                    tokio::task::yield_now().await;
                    assert_eq!(RootContext::current(), before);
                    context().await
                }
            }),
        )
        .layer(middleware::from_fn(AtContextMiddleware::handle));
    let mut tasks = tokio::task::JoinSet::new();
    for i in 0..24 {
        let router = router.clone();
        tasks.spawn(async move {
            let expected = match i % 3 {
                0 => "none",
                1 => "tc:one",
                _ => "tc:two",
            };
            let mut request = Request::builder().uri("/");
            if expected != "none" {
                request = request.header("TX_XID", expected);
            }
            let response = router
                .oneshot(request.body(Body::empty()).unwrap())
                .await
                .unwrap();
            assert_eq!(
                to_bytes(response.into_body(), 1024).await.unwrap(),
                expected
            );
            assert!(RootContext::current().is_none());
        });
    }
    tokio::time::timeout(Duration::from_secs(5), async {
        while let Some(result) = tasks.join_next().await {
            result.unwrap();
        }
    })
    .await
    .unwrap();
}

#[tokio::test]
async fn cancellation_drops_original_business_future_and_restores_parent() {
    struct Dropped(Arc<AtomicBool>);
    impl Drop for Dropped {
        fn drop(&mut self) {
            self.0.store(true, Ordering::SeqCst);
        }
    }
    let entered = Arc::new(tokio::sync::Notify::new());
    let dropped = Arc::new(AtomicBool::new(false));
    let signal = entered.clone();
    let drop_flag = dropped.clone();
    let router = Router::new()
        .route(
            "/",
            get(move || {
                let signal = signal.clone();
                let drop_flag = drop_flag.clone();
                async move {
                    let _guard = Dropped(drop_flag);
                    assert_eq!(RootContext::current().unwrap().xid().as_str(), "tc:pending");
                    signal.notify_one();
                    std::future::pending::<String>().await
                }
            }),
        )
        .layer(middleware::from_fn(AtContextMiddleware::handle));
    RootContext::scope(Some(participant("tc:outer")),async {
        let mut request=Box::pin(router.oneshot(Request::builder().uri("/").header("TX_XID","tc:pending").body(Body::empty()).unwrap()));
        tokio::time::timeout(Duration::from_secs(3),async {tokio::select!{_=&mut request=>panic!("pending handler returned"),_=entered.notified()=>{}}}).await.unwrap();
        drop(request);assert!(dropped.load(Ordering::SeqCst));assert_eq!(RootContext::current().unwrap().xid().as_str(),"tc:outer");
    }).await;
    assert!(RootContext::current().is_none());
}

#[tokio::test]
async fn panic_and_error_response_restore_original_context() {
    use futures_util::FutureExt;
    async fn panicking() -> &'static str {
        assert_eq!(RootContext::current().unwrap().xid().as_str(), "tc:panic");
        panic!("owned business panic")
    }
    RootContext::scope(Some(participant("tc:outer")), async {
        let router = Router::new()
            .route("/", get(panicking))
            .layer(middleware::from_fn(AtContextMiddleware::handle));
        let request = Request::builder()
            .uri("/")
            .header("TX_XID", "tc:panic")
            .body(Body::empty())
            .unwrap();
        assert!(std::panic::AssertUnwindSafe(router.oneshot(request))
            .catch_unwind()
            .await
            .is_err());
        assert_eq!(RootContext::current().unwrap().xid().as_str(), "tc:outer");
        let response = app()
            .oneshot(
                Request::builder()
                    .uri("/")
                    .header("TX_BRANCH_TYPE", "TCC")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(response.status(), StatusCode::BAD_REQUEST);
        assert_eq!(RootContext::current().unwrap().xid().as_str(), "tc:outer");
    })
    .await;
}

#[tokio::test]
async fn authentication_runs_before_identity_and_no_spawn_or_stream_inheritance() {
    use axum::{
        body::Bytes,
        extract::Request as AxumRequest,
        middleware::Next,
        response::{IntoResponse, Response},
    };
    async fn authenticate(request: AxumRequest, next: Next) -> Response {
        if request
            .headers()
            .get("authorization")
            .is_none_or(|v| v != "Bearer fixture-only")
        {
            return StatusCode::UNAUTHORIZED.into_response();
        }
        next.run(request).await
    }
    let router = app().layer(middleware::from_fn(authenticate));
    let response = router
        .clone()
        .oneshot(
            Request::builder()
                .uri("/")
                .header("TX_BRANCH_TYPE", "TCC")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::UNAUTHORIZED);
    let response = router
        .oneshot(
            Request::builder()
                .uri("/")
                .header("authorization", "Bearer fixture-only")
                .header("TX_BRANCH_TYPE", "TCC")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    let stream = Router::new()
        .route(
            "/",
            get(|| async {
                assert_eq!(RootContext::current().unwrap().xid().as_str(), "tc:handler");
                assert!(tokio::spawn(async { RootContext::current().is_none() })
                    .await
                    .unwrap());
                Body::from_stream(futures_util::stream::once(async {
                    Ok::<_, std::io::Error>(Bytes::from(
                        RootContext::current().unwrap().xid().as_str().to_owned(),
                    ))
                }))
            }),
        )
        .layer(middleware::from_fn(AtContextMiddleware::handle));
    RootContext::scope(Some(participant("tc:outer")), async {
        let response = stream
            .oneshot(
                Request::builder()
                    .uri("/")
                    .header("TX_XID", "tc:handler")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(
            to_bytes(response.into_body(), 1024).await.unwrap(),
            "tc:outer",
            "response body unexpectedly retained handler context"
        );
    })
    .await;
}

#[tokio::test]
async fn full_header_map_reports_capacity_without_panic_or_partial_change() {
    let mut headers = HeaderMap::new();
    let mut full = false;
    for i in 0..40_000 {
        if headers
            .try_insert(
                http::HeaderName::from_bytes(format!("x-fill-{i}").as_bytes()).unwrap(),
                HeaderValue::from_static("v"),
            )
            .is_err()
        {
            full = true;
            break;
        }
    }
    assert!(full);
    let before = headers.clone();
    RootContext::scope(Some(participant("tc:full")), async {
        assert_eq!(
            HttpXidHeaders::inject(&mut headers),
            Err(seata_axum::AxumPropagationError::HeaderCapacity)
        );
        assert_eq!(headers, before);
        headers.remove("x-fill-0");
        headers.insert("tx_xid", HeaderValue::from_static("stale"));
        HttpXidHeaders::inject(&mut headers).unwrap();
        assert_eq!(headers["tx_xid"], "tc:full");
    })
    .await;
}

#[tokio::test]
async fn real_tcp_server_preserves_identity_and_rejects_duplicate_wire_fields() {
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let (stop, stopped) = tokio::sync::oneshot::channel();
    let serving = tokio::spawn(async {
        axum::serve(listener, app())
            .with_graceful_shutdown(async {
                let _ = stopped.await;
            })
            .await
            .unwrap();
    });
    for (fields, status, expected) in [
        ("TX_XID: tc:wire\r\n", "200 OK", "tc:wire"),
        ("", "200 OK", "none"),
        (
            "TX_XID: PRIVATE:one\r\nTX_XID: PRIVATE:two\r\n",
            "400 Bad Request",
            "duplicate_transaction_identity",
        ),
    ] {
        let mut stream = tokio::net::TcpStream::connect(address).await.unwrap();
        stream
            .write_all(
                format!("GET / HTTP/1.1\r\nHost: localhost\r\n{fields}Connection: close\r\n\r\n")
                    .as_bytes(),
            )
            .await
            .unwrap();
        let mut response = Vec::new();
        tokio::time::timeout(
            Duration::from_secs(3),
            stream.take(16384).read_to_end(&mut response),
        )
        .await
        .unwrap()
        .unwrap();
        let response = String::from_utf8(response).unwrap();
        assert!(
            response.starts_with(&format!("HTTP/1.1 {status}\r\n")),
            "{response}"
        );
        assert!(response.contains(expected));
        if status.starts_with("400") {
            assert!(!response.contains("PRIVATE"));
        }
    }
    stop.send(()).unwrap();
    tokio::time::timeout(Duration::from_secs(3), serving)
        .await
        .unwrap()
        .unwrap();
}
