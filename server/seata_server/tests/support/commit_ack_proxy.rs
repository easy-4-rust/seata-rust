//! 实际 MySQL COMMIT OK 的独占 TCP 屏障，不伪造数据库响应。
use std::{
    io,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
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

/// 一次真实连接的提交响应截留器，仅用于独占明文测试。
pub struct CommitAckProxy {
    pub address: std::net::SocketAddr,
    pub durable: oneshot::Receiver<()>,
    pub cut: oneshot::Sender<()>,
    pub task: tokio::task::JoinHandle<()>,
}
impl CommitAckProxy {
    /// 参数为真实 MySQL 端口；返回本机代理与持久提交屏障。
    pub async fn start(port: u16) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let (durable_tx, durable_rx) = oneshot::channel();
        let (cut_tx, cut_rx) = oneshot::channel();
        let task = tokio::spawn(async move {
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
        Self {
            address,
            durable: durable_rx,
            cut: cut_tx,
            task,
        }
    }
}
