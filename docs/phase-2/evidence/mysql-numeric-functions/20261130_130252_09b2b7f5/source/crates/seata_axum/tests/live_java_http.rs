//! 原 TC 联试中的真实 Axum 中间服务；HTTP 字节承载业务，文件仅供控制和独立观察。
#![allow(clippy::unwrap_used)]
use axum::{
    body::{to_bytes, Body},
    extract::{Request, State},
    http::{HeaderValue, StatusCode},
    middleware::{self, Next},
    response::{IntoResponse, Response},
    routing::post,
    Router,
};
use seata_axum::{AtContextMiddleware, HttpXidHeaders};
use seata_tm::{GlobalTransactionRole, HttpXidPropagation, RootContext};
use std::{
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicUsize, Ordering},
        Arc,
    },
    time::Duration,
};
use tokio::io::{AsyncReadExt, AsyncWriteExt};

struct RelayState {
    out: PathBuf,
    java_port: u16,
    requests: AtomicUsize,
}
fn save(out: &Path, name: &str, value: serde_json::Value) {
    let temporary = out.join(format!("{name}.tmp"));
    std::fs::write(&temporary, serde_json::to_vec_pretty(&value).unwrap()).unwrap();
    std::fs::rename(temporary, out.join(name)).unwrap();
}
async fn observe(State(state): State<Arc<RelayState>>, request: Request, next: Next) -> Response {
    let before = RootContext::current();
    let response = next.run(request).await;
    let after = RootContext::current();
    save(
        &state.out,
        "axum-outer.json",
        serde_json::json!({"pid":std::process::id(),"before":before.map(|v|v.xid().as_str().to_owned()),"after":after.map(|v|v.xid().as_str().to_owned())}),
    );
    response
}
async fn participant(State(state): State<Arc<RelayState>>, request: Request) -> Response {
    assert_eq!(
        state.requests.fetch_add(1, Ordering::SeqCst),
        0,
        "business HTTP was retried"
    );
    let context = RootContext::current().unwrap();
    assert_eq!(context.role(), GlobalTransactionRole::Participant);
    assert!(context.deadline().is_none());
    let (mut parts, body) = request.into_parts();
    assert!(to_bytes(body, 0).await.unwrap().is_empty());
    // 先故意放置两个旧值；正式适配器必须按原 handler 的 Participant 替换全部身份。
    parts
        .headers
        .append("tx_xid", HeaderValue::from_static("stale:discard"));
    HttpXidHeaders::inject(&mut parts.headers).unwrap();
    assert_eq!(parts.headers.get_all("tx_xid").iter().count(), 1);
    parts.headers.insert(
        "host",
        HeaderValue::from_str(&format!("127.0.0.1:{}", state.java_port)).unwrap(),
    );
    parts
        .headers
        .insert("connection", HeaderValue::from_static("close"));
    parts
        .headers
        .insert("content-length", HeaderValue::from_static("0"));
    let mut bytes = b"POST /participant HTTP/1.1\r\n".to_vec();
    for (name, value) in &parts.headers {
        bytes.extend_from_slice(if name.as_str() == "tx_xid" {
            HttpXidPropagation::XID_HEADER.as_bytes()
        } else {
            name.as_str().as_bytes()
        });
        bytes.extend_from_slice(b": ");
        bytes.extend_from_slice(value.as_bytes());
        bytes.extend_from_slice(b"\r\n");
    }
    bytes.extend_from_slice(b"\r\n");
    std::fs::write(state.out.join("axum-java-request.http"), &bytes).unwrap();
    let mut connection = tokio::time::timeout(
        Duration::from_secs(5),
        tokio::net::TcpStream::connect(("127.0.0.1", state.java_port)),
    )
    .await
    .unwrap()
    .unwrap();
    save(
        &state.out,
        "axum-request.json",
        serde_json::json!({"pid":std::process::id(),"xid":context.xid().as_str(),"role":format!("{:?}",context.role()),"deadline_known":context.deadline().is_some(),
        "requests":state.requests.load(Ordering::SeqCst),"upstream_local_port":connection.local_addr().unwrap().port(),"java_port":state.java_port,"outbound_xid_values":parts.headers.get_all("tx_xid").iter().count()}),
    );
    tokio::time::timeout(Duration::from_secs(30), async {
        while !state.out.join("axum-forward-release").exists() {
            tokio::time::sleep(Duration::from_millis(10)).await;
        }
    })
    .await
    .unwrap();
    assert_eq!(
        RootContext::current().unwrap(),
        context,
        "handler context changed while original socket was held"
    );
    connection.write_all(&bytes).await.unwrap();
    let mut raw = Vec::new();
    tokio::time::timeout(
        Duration::from_secs(90),
        connection.take(65_537).read_to_end(&mut raw),
    )
    .await
    .unwrap()
    .unwrap();
    assert!(raw.len() <= 65_536);
    std::fs::write(state.out.join("axum-java-response.http"), &raw).unwrap();
    let split = raw.windows(4).position(|w| w == b"\r\n\r\n").unwrap();
    let head = std::str::from_utf8(&raw[..split]).unwrap();
    let code = head
        .lines()
        .next()
        .unwrap()
        .split_whitespace()
        .nth(1)
        .unwrap()
        .parse::<u16>()
        .unwrap();
    let length = head
        .lines()
        .skip(1)
        .filter_map(|l| l.split_once(':'))
        .find_map(|(n, v)| {
            n.eq_ignore_ascii_case("content-length")
                .then(|| v.trim().parse::<usize>().unwrap())
        })
        .unwrap();
    let body = raw[split + 4..].to_vec();
    assert_eq!(body.len(), length, "original Java HTTP body truncated");
    (
        StatusCode::from_u16(code).unwrap(),
        [("content-type", "application/json")],
        Body::from(body),
    )
        .into_response()
}

#[tokio::test]
#[ignore = "requires fixed original Java TC/HTTP/RM and native_java_rust_http_global.py --axum"]
async fn owned_axum_java_relay() {
    tokio::time::timeout(Duration::from_secs(180),async {
        let out=PathBuf::from(std::env::var("SEATA_AXUM_OUT").unwrap());
        let state=Arc::new(RelayState{java_port:std::env::var("SEATA_AXUM_JAVA_PORT").unwrap().parse().unwrap(),out:out.clone(),requests:AtomicUsize::new(0)});
        let app=Router::new().route("/participant",post(participant))
            .layer(middleware::from_fn(AtContextMiddleware::handle))
            .layer(middleware::from_fn_with_state(state.clone(),observe)).with_state(state.clone());
        let listener=tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        save(&out,"axum-ready.json",serde_json::json!({"pid":std::process::id(),"port":listener.local_addr().unwrap().port(),"context":RootContext::current().map(|v|v.xid().as_str().to_owned())}));
        let stop=out.clone();axum::serve(listener,app).with_graceful_shutdown(async move {
            while !stop.join("axum-stop").exists(){tokio::time::sleep(Duration::from_millis(20)).await;}
        }).await.unwrap();
        assert_eq!(state.requests.load(Ordering::SeqCst),1);assert!(RootContext::current().is_none());
        save(&out,"axum-stopped.json",serde_json::json!({"pid":std::process::id(),"requests":1,"context":RootContext::current().map(|v|v.xid().as_str().to_owned())}));
    }).await.unwrap();
}
