#![allow(clippy::unwrap_used)]
use sha2::{Digest, Sha256};
use std::fmt::Write as FormatWrite;
use std::{
    fs::File,
    io::Write,
    net::SocketAddr,
    path::PathBuf,
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc, Mutex,
    },
    time::Duration,
};
use tokio::{
    io::{AsyncRead, AsyncReadExt, AsyncWrite, AsyncWriteExt},
    net::{TcpListener, TcpStream},
    task::JoinSet,
};
use tokio_rustls::{
    rustls::{
        self,
        pki_types::{CertificateDer, PrivatePkcs8KeyDer},
        RootCertStore, ServerConfig,
    },
    TlsAcceptor,
};

/// 原 TC 回环前端的受控测试侧车，仅记录并原字节转发。
/// 对应 Java: NettyServerBootstrap 的测试 TLS 终止补充，不修改原 TC。
#[derive(Clone)]
pub struct TcTlsSidecar {
    log: Arc<Mutex<File>>,
    sequence: Arc<AtomicU64>,
    pins: Arc<Vec<String>>,
    acceptor: TlsAcceptor,
    backend: SocketAddr,
    fault: Option<Arc<super::tcc_report_fault::TccReportFault>>,
}

impl TcTlsSidecar {
    /// 参数为证书字节；返回原始 DER 的 SHA-256 十六进制摘要。
    pub fn digest(bytes: &[u8]) -> String {
        format!("{:x}", Sha256::digest(bytes))
    }

    fn record(&self, fields: &str) {
        let mut file = self.log.lock().unwrap();
        let sequence = self.sequence.fetch_add(1, Ordering::SeqCst);
        writeln!(file, "{{\"sequence\":{sequence},{fields}}}").unwrap();
        file.flush().unwrap();
    }

    /// 环境变量指定自有材料、输出及回环原 TC；返回所有任务真正关闭后的结果。
    pub async fn run() {
        let material = PathBuf::from(std::env::var("SEATA_TLS_MATERIAL").unwrap());
        let out = PathBuf::from(std::env::var("SEATA_TLS_OUT").unwrap());
        assert!(material.is_absolute() && out.is_absolute());
        let backend: SocketAddr = std::env::var("SEATA_TLS_BACKEND").unwrap().parse().unwrap();
        assert!(backend.ip().is_loopback() && backend.port() > 0);
        let read = |name| std::fs::read(material.join(name)).unwrap();
        let root = read("root.der");
        let server = read("server.der");
        let pins = Arc::new(vec![
            Self::digest(&read("client.der")),
            Self::digest(&read("renewed-client.der")),
        ]);
        assert_ne!(pins[0], pins[1]);
        let mut roots = RootCertStore::empty();
        roots.add(CertificateDer::from(root.clone())).unwrap();
        let verifier = rustls::server::WebPkiClientVerifier::builder_with_provider(
            Arc::new(roots),
            Arc::new(rustls::crypto::ring::default_provider()),
        )
        .build()
        .unwrap();
        let config =
            ServerConfig::builder_with_provider(Arc::new(rustls::crypto::ring::default_provider()))
                .with_protocol_versions(&[&rustls::version::TLS13])
                .unwrap()
                .with_client_cert_verifier(verifier)
                .with_single_cert(
                    vec![CertificateDer::from(server.clone())],
                    PrivatePkcs8KeyDer::from(read("server.key.der")).into(),
                )
                .unwrap();
        let owner = Self {
            log: Arc::new(Mutex::new(
                File::create(out.join("native-events.jsonl")).unwrap(),
            )),
            sequence: Arc::new(AtomicU64::new(1)),
            pins: pins.clone(),
            acceptor: TlsAcceptor::from(Arc::new(config)),
            backend,
            fault: super::tcc_report_fault::TccReportFault::configured().map(Arc::new),
        };
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        std::fs::write(out.join("ready.json"), format!("{{\"pid\":{},\"address\":\"{}\",\"backend\":\"{}\",\"tls\":\"TLS1.3\",\"client_auth_required\":true,\"root_sha256\":\"{}\",\"server_sha256\":\"{}\",\"client_pins\":[\"{}\",\"{}\"]}}", std::process::id(), listener.local_addr().unwrap(), backend, Self::digest(&root), Self::digest(&server), pins[0], pins[1])).unwrap();
        let mut tasks = JoinSet::new();
        let mut connections = 0_u64;
        loop {
            tokio::select! {
                value = listener.accept() => {
                    let (socket, _) = value.unwrap();
                    connections += 1;
                    let clone = owner.clone();
                    tasks.spawn(async move { clone.connection(socket, connections).await; });
                }
                _ = tokio::time::sleep(Duration::from_millis(20)) => {
                    if out.join("stop").exists() { break; }
                }
            }
            while let Some(value) = tasks.try_join_next() {
                value.unwrap();
            }
        }
        drop(listener);
        tokio::time::timeout(Duration::from_secs(30), async {
            while let Some(value) = tasks.join_next().await {
                value.unwrap();
            }
        })
        .await
        .unwrap();
        owner.record(&format!(
            "\"event\":\"stopped\",\"connections\":{connections},\"active_handlers\":0"
        ));
        owner.log.lock().unwrap().sync_all().unwrap();
        if let Some(fault) = &owner.fault {
            std::fs::write(out.join("fault-result.json"), fault.summary_json()).unwrap();
        }
    }

    async fn connection(self, socket: TcpStream, connection: u64) {
        let handshake =
            tokio::time::timeout(Duration::from_secs(5), self.acceptor.accept(socket)).await;
        let mut stream = match handshake {
            Ok(Ok(value)) => value,
            failed => {
                let reason = match failed {
                    Ok(Err(ref error))
                        if matches!(
                            error
                                .get_ref()
                                .and_then(|inner| inner.downcast_ref::<rustls::Error>()),
                            Some(rustls::Error::NoCertificatesPresented)
                        ) =>
                    {
                        "missing_client_cert"
                    }
                    Err(_) => "timeout",
                    _ => "tls_handshake",
                };
                self.record(&format!("\"event\":\"handshake_rejected\",\"reason\":\"{reason}\",\"connection\":{connection},\"native_bytes_forwarded\":0"));
                return;
            }
        };
        let state = stream.get_ref().1;
        assert_eq!(
            state.protocol_version(),
            Some(rustls::ProtocolVersion::TLSv1_3)
        );
        let peer = Self::digest(state.peer_certificates().unwrap()[0].as_ref());
        if !self.pins.contains(&peer) {
            self.record(&format!("\"event\":\"identity_rejected\",\"peer_sha256\":\"{peer}\",\"connection\":{connection},\"native_bytes_forwarded\":0"));
            return;
        }
        let cipher = format!("{:?}", state.negotiated_cipher_suite().unwrap().suite());
        let mut backend = TcpStream::connect(self.backend).await.unwrap();
        self.record(&format!("\"event\":\"connected\",\"connection\":{connection},\"tls\":\"TLS1.3\",\"cipher\":\"{cipher}\",\"peer_sha256\":\"{peer}\""));
        let (client_read, client_write) = tokio::io::split(&mut stream);
        let (server_read, server_write) = backend.split();
        let (retire, _) = tokio::sync::watch::channel(false);
        let (up, down) = tokio::join!(
            self.copy(
                client_read,
                server_write,
                connection,
                "sdk-to-tc",
                retire.clone()
            ),
            self.copy(server_read, client_write, connection, "tc-to-sdk", retire)
        );
        self.record(&format!("\"event\":\"closed\",\"connection\":{connection},\"upstream_bytes\":{up},\"downstream_bytes\":{down}"));
    }

    fn frame_record(&self, frame: &[u8], connection: u64, direction: &str, delivered: bool) {
        let head = usize::from(u16::from_be_bytes(frame[7..9].try_into().unwrap()));
        let id = i32::from_be_bytes(frame[12..16].try_into().unwrap());
        let payload = if head == frame.len() {
            "null".into()
        } else {
            u16::from_be_bytes(frame[head..head + 2].try_into().unwrap()).to_string()
        };
        let mut hex = String::with_capacity(frame.len() * 2);
        for byte in frame {
            write!(&mut hex, "{byte:02x}").unwrap();
        }
        let action = if delivered {
            "forward"
        } else {
            "drop_and_close"
        };
        self.record(&format!("\"event\":\"wire\",\"connection\":{connection},\"direction\":\"{direction}\",\"id\":{id},\"kind\":{},\"payload_type\":{payload},\"frame_hex\":\"{hex}\",\"sha256\":\"{}\",\"action\":\"{action}\",\"delivery_count\":{}",frame[9],Self::digest(frame),u8::from(delivered)));
    }

    async fn copy<R: AsyncRead + Unpin, W: AsyncWrite + Unpin>(
        &self,
        mut reader: R,
        mut writer: W,
        connection: u64,
        direction: &str,
        retire: tokio::sync::watch::Sender<bool>,
    ) -> u64 {
        let mut stopped = retire.subscribe();
        let mut pending = Vec::new();
        let mut buffer = [0u8; 16384];
        let mut total = 0;
        'stream: loop {
            let count = tokio::select! {
                _ = stopped.changed() => {pending.clear();0},
                value=reader.read(&mut buffer) => value.unwrap_or_default(),
            };
            if count == 0 {
                break;
            }
            pending.extend_from_slice(&buffer[..count]);
            while pending.len() >= 16 {
                assert_eq!(&pending[..2], b"\xda\xda");
                assert!([1, 2].contains(&pending[2]));
                let length = u32::from_be_bytes(pending[3..7].try_into().unwrap()) as usize;
                let head = usize::from(u16::from_be_bytes(pending[7..9].try_into().unwrap()));
                assert!((16..=8 * 1024 * 1024).contains(&length) && (16..=length).contains(&head));
                if pending.len() < length {
                    break;
                }
                let frame: Vec<u8> = pending.drain(..length).collect();
                let (forward, close) = if let Some(fault) = &self.fault {
                    fault
                        .before_frame(connection, direction == "sdk-to-tc", &frame)
                        .await
                } else {
                    (true, false)
                };
                if forward {
                    if writer.write_all(&frame).await.is_err() {
                        // 接收方已退休，未成功转发的尾部不能计入线缆交付字节。
                        pending.clear();
                        let _ = retire.send(true);
                        break 'stream;
                    }
                    total += frame.len() as u64;
                    self.frame_record(&frame, connection, direction, true);
                    if let Some(fault) = &self.fault {
                        fault.after_frame(connection, direction == "sdk-to-tc", &frame);
                    }
                } else {
                    self.frame_record(&frame, connection, direction, false);
                }
                if close {
                    let _ = retire.send(true);
                    pending.clear();
                    break 'stream;
                }
            }
        }
        assert!(
            pending.is_empty(),
            "owned stream ended inside a native frame"
        );
        let _ = writer.shutdown().await;
        total
    }
}
