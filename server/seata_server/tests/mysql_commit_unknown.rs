//! 原 MySQL 持久 COMMIT 的真实 OK 丢失；原操作凭据协调，不重写会话。
#![allow(clippy::unwrap_used)]
use seata_protocol::GlobalStatus;
use seata_server::{
    GlobalSession, MySqlTransactionStore, StoreCommand, StoreError, TransactionStore,
};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{
    io,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
    time::Duration,
};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
    sync::oneshot,
};

async fn packet(read: &mut (impl AsyncRead + Unpin)) -> io::Result<Vec<u8>> {
    let mut header = [0u8; 4];
    read.read_exact(&mut header).await?;
    let size =
        usize::from(header[0]) | (usize::from(header[1]) << 8) | (usize::from(header[2]) << 16);
    if size > 1_048_576 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "owned proxy packet budget",
        ));
    }
    let mut bytes = vec![0; 4 + size];
    bytes[..4].copy_from_slice(&header);
    read.read_exact(&mut bytes[4..]).await?;
    Ok(bytes)
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and actual COMMIT response barrier"]
async fn lost_commit_ack_reconciles_original_receipt_without_second_write() {
    let port: u16 = std::env::var("SEATA_TC_STORE_MYSQL_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let password = std::env::var("SEATA_TC_STORE_PASSWORD").unwrap();
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(port)
        .username("root")
        .password(&password)
        .database("tc_store")
        .ssl_mode(MySqlSslMode::Disabled);
    let direct = MySqlPoolOptions::new()
        .max_connections(2)
        .connect_with(options.clone())
        .await
        .unwrap();
    sqlx::raw_sql(include_str!("../migrations/001_session_store.sql"))
        .execute(&direct)
        .await
        .unwrap();
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let (durable_tx, durable_rx) = oneshot::channel();
    let (cut_tx, cut_rx) = oneshot::channel();
    let proxy = tokio::spawn(async move {
        let (client, _) = listener.accept().await.unwrap();
        let server = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
        let (mut cr, mut cw) = client.into_split();
        let (mut sr, mut sw) = server.into_split();
        let commit = Arc::new(AtomicBool::new(false));
        let sent = commit.clone();
        let forward = tokio::spawn(async move {
            while let Ok(raw) = packet(&mut cr).await {
                if raw[4..].first() == Some(&3) && raw[5..].eq_ignore_ascii_case(b"COMMIT") {
                    sent.store(true, Ordering::SeqCst);
                }
                if sw.write_all(&raw).await.is_err() {
                    break;
                }
            }
        });
        let mut signal = Some(durable_tx);
        let mut cut = Some(cut_rx);
        while let Ok(raw) = packet(&mut sr).await {
            if commit.load(Ordering::SeqCst) && raw[4..].first() == Some(&0) {
                signal.take().unwrap().send(()).unwrap();
                let _ = cut.take().unwrap().await;
                break;
            }
            if cw.write_all(&raw).await.is_err() {
                break;
            }
        }
        forward.abort();
        let _ = forward.await;
    });
    let through = MySqlPoolOptions::new()
        .max_connections(1)
        .connect_with(options.port(address.port()))
        .await
        .unwrap();
    let store = MySqlTransactionStore::new(through.clone());
    let original = GlobalSession::new(
        "127.0.0.1:8091:900".into(),
        900,
        GlobalStatus::Begin,
        1000,
        500,
    )
    .unwrap();
    let command = StoreCommand::CreateGlobal(original.clone());
    let task = tokio::spawn(async move { store.apply("lost-ack-original", command).await });
    tokio::time::timeout(Duration::from_secs(10), durable_rx)
        .await
        .unwrap()
        .unwrap();
    let reopened = MySqlTransactionStore::new(direct.clone());
    assert_eq!(
        reopened.receipt("lost-ack-original").await.unwrap(),
        Some(1)
    );
    assert_eq!(
        reopened.load_global(original.xid()).await.unwrap(),
        Some((original.clone(), 1))
    );
    assert!(!task.is_finished());
    cut_tx.send(()).unwrap();
    proxy.await.unwrap();
    let result = tokio::time::timeout(Duration::from_secs(10), task)
        .await
        .unwrap()
        .unwrap();
    assert_eq!(result, Err(StoreError::CommitUnknown));
    assert_eq!(
        reopened
            .apply(
                "lost-ack-original",
                StoreCommand::CreateGlobal(original.clone())
            )
            .await
            .unwrap(),
        1
    );
    let count:i64=sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_receipt_v1 WHERE operation_id=X'6c6f73742d61636b2d6f726967696e616c'").fetch_one(&direct).await.unwrap();
    assert_eq!(count, 1);
    assert_eq!(
        reopened.load_global(original.xid()).await.unwrap(),
        Some((original, 1))
    );
    through.close().await;
    direct.close().await;
    println!("TC_STORE_ACTUAL_DURABLE_COMMIT_ACK_LOST_ORIGINAL_RECEIPT_RECONCILED");
}
