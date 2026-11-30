//! 实际 JDK HTTP / 原 Java 拦截器与正式 Rust 传播器双向互通；HTTP 编解码只作传输夹具。
#![allow(clippy::unwrap_used)]
use seata_tm::{GlobalTransactionRole, HttpXidPropagation, RootContext, TransactionContext, Xid};
use std::time::Duration;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
};

async fn headers(socket: &mut TcpStream) -> String {
    let mut raw = Vec::new();
    while !raw.ends_with(b"\r\n\r\n") {
        assert!(raw.len() < 65536);
        let byte = socket.read_u8().await.unwrap();
        raw.push(byte);
    }
    String::from_utf8(raw).unwrap()
}

#[tokio::test]
#[ignore = "requires owned Java original HTTP interceptor; http_xid_native.py"]
async fn original_java_http_roundtrip_preserves_xid_and_clears_both_workers() {
    tokio::time::timeout(Duration::from_secs(60), run())
        .await
        .unwrap();
}

async fn run() {
    let port: u16 = std::env::var("SEATA_HTTP_ORACLE_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let out = std::path::PathBuf::from(std::env::var("SEATA_HTTP_ORACLE_OUT").unwrap());
    for (index, expected) in [
        Some("127.0.0.1:8091:9007199254740993"),
        Some("Opaque%3AIdentity:CaseSensitive"),
        None,
        Some("final:identity"),
    ]
    .into_iter()
    .enumerate()
    {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let callback_port = listener.local_addr().unwrap().port();
        let callback = tokio::spawn(async move {
            let (mut socket, _) = listener.accept().await.unwrap();
            let request = headers(&mut socket).await;
            assert!(request.starts_with("GET /participant HTTP/1.1\r\n"));
            let fields: Vec<_> = request
                .split("\r\n")
                .skip(1)
                .filter_map(|line| line.split_once(':'))
                .map(|(name, value)| (name, value.strip_prefix(' ').unwrap_or(value).as_bytes()))
                .collect();
            let body = RootContext::scope(
                Some(TransactionContext::participant(
                    Xid::parse("outer-worker".into()).unwrap(),
                )),
                async {
                    let value = HttpXidPropagation::scope(fields, || {
                        let current = RootContext::current();
                        assert_eq!(current.as_ref().map(|v| v.xid().as_str()), expected);
                        if let Some(value) = current {
                            assert_eq!(value.role(), GlobalTransactionRole::Participant);
                            assert!(value.deadline().is_none());
                        }
                        async {
                            tokio::task::yield_now().await;
                            format!(
                                "rust:{}",
                                RootContext::current()
                                    .as_ref()
                                    .map_or("-", |v| v.xid().as_str())
                            )
                        }
                    })
                    .await
                    .unwrap();
                    assert_eq!(
                        RootContext::current().unwrap().xid().as_str(),
                        "outer-worker"
                    );
                    value
                },
            )
            .await;
            assert!(RootContext::current().is_none());
            socket
                .write_all(
                    format!(
                        "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                        body.len(),
                        body
                    )
                    .as_bytes(),
                )
                .await
                .unwrap();
            socket.shutdown().await.unwrap();
            request
        });
        let context = expected
            .map(|value| TransactionContext::participant(Xid::parse(value.into()).unwrap()));
        let response = RootContext::scope(context, async {
            let mut fields = vec![("tx_xid".into(), b"stale-must-disappear".to_vec())];
            HttpXidPropagation::inject(&mut fields).unwrap();
            let mut request = format!("GET /roundtrip/{callback_port} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n");
            for (name, value) in fields {
                let name = if index == 1 { name.to_ascii_lowercase() } else { name };
                request.push_str(&format!("{}: {}\r\n", name, String::from_utf8(value).unwrap()));
            }
            request.push_str("\r\n");
            std::fs::write(out.join(format!("{index}-rust-request.http")), &request).unwrap();
            let mut socket = TcpStream::connect(("127.0.0.1", port)).await.unwrap(); socket.write_all(request.as_bytes()).await.unwrap();
            let mut response = Vec::new(); socket.read_to_end(&mut response).await.unwrap(); String::from_utf8(response).unwrap()
        }).await;
        assert!(RootContext::current().is_none());
        std::fs::write(out.join(format!("{index}-java-response.http")), &response).unwrap();
        assert!(response.starts_with("HTTP/1.1 200 OK\r\n"), "{response}");
        assert_eq!(
            response.split_once("\r\n\r\n").unwrap().1,
            format!(
                "java:{}\nrust:{}",
                expected.unwrap_or("-"),
                expected.unwrap_or("-")
            )
        );
        std::fs::write(
            out.join(format!("{index}-java-request.http")),
            callback.await.unwrap(),
        )
        .unwrap();
    }
    println!("HTTP_XID_NATIVE_PASS cases=4");
}
