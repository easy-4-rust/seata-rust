//! 自有loopback非TLS测试：扣住指定客户端原始MySQL帧，不改写任何协议内容。
use std::{
    io,
    sync::{Arc, Mutex},
};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream},
    sync::{oneshot, Notify},
    task::{JoinHandle, JoinSet},
};

/// 原 QUIT 尚未送往真实 MySQL 时的测试屏障。对应 Java: 无直接对象；Rust 关闭时序夹具。
pub struct MySqlQuitProxy {
    pub port: u16,
    captured_packet: Arc<Mutex<Option<Vec<u8>>>>,
    release: Arc<Notify>,
    stop: Option<oneshot::Sender<()>>,
    owner: JoinHandle<()>,
}
impl MySqlQuitProxy {
    /// 参数为真实 MySQL 端口、原 QUIT 前缀及错误响应开关；返回独占测试代理。
    pub async fn start(upstream_port: u16, command_prefix: Vec<u8>, extra_response: bool) -> Self {
        assert_eq!(command_prefix, [1]);
        let listener = TcpListener::bind("127.0.0.1:0")
            .await
            .expect("owned query barrier bind");
        let port = listener.local_addr().expect("query barrier address").port();
        let captured_packet = Arc::new(Mutex::new(None));
        let release = Arc::new(Notify::new());
        let (stop, mut stopping) = oneshot::channel();
        let record = captured_packet.clone();
        let gate = release.clone();
        let owner = tokio::spawn(async move {
            let mut workers = JoinSet::new();
            let mut connections = 0;
            loop {
                tokio::select! {
                    _=&mut stopping=>break,
                    Some(_)=workers.join_next(),if !workers.is_empty()=>{},
                    incoming=listener.accept()=>{
                        let Ok((client,_))=incoming else{break};connections+=1;if connections>8{drop(client);continue;}
                        let record=record.clone();let gate=gate.clone();let prefix=command_prefix.clone();
                        workers.spawn(async move {
                            let server=TcpStream::connect(("127.0.0.1",upstream_port)).await?;
                            let (mut client_read,client_write)=client.into_split();let(mut server_read,mut server_write)=server.into_split();
                            let writer=Arc::new(tokio::sync::Mutex::new(client_write));
                            let forward=async {
                                loop {
                                    let mut header=[0u8;4];
                                    if let Err(error)=client_read.read_exact(&mut header).await{
                                        return if error.kind()==io::ErrorKind::UnexpectedEof{Ok(())}else{Err(error)};
                                    }
                                    let length=u32::from_le_bytes([header[0],header[1],header[2],0]) as usize;
                                    if length>1_048_576{return Err(io::Error::new(io::ErrorKind::InvalidData,"test client frame exceeds budget"));}
                                    let mut payload=vec![0;length];client_read.read_exact(&mut payload).await?;
                                    // 原 QUIT 已完整收到但未转发，服务端尚不能因此包关闭会话。
                                    let pause=if payload.starts_with(&prefix){
                                        let mut captured=record.lock().expect("test capture record");
                                        if captured.is_none(){let mut raw=header.to_vec();raw.extend_from_slice(&payload);*captured=Some(raw);true}else{false}
                                    }else{false};
                                    if pause{
                                        gate.notified().await;
                                        if extra_response {
                                            writer.lock().await.write_all(&[0x55]).await?;
                                            return Ok(());
                                        }
                                    }
                                    server_write.write_all(&header).await?;server_write.write_all(&payload).await?;
                                }
                            };
                            let backward=async {
                                let mut buffer=[0;8192];
                                loop {
                                    let count=server_read.read(&mut buffer).await?;
                                    if count==0{return Ok(());}
                                    writer.lock().await.write_all(&buffer[..count]).await?;
                                }
                            };
                            // 任一方向EOF立即释放两端；不能让测试代理自己延长已取消的数据库会话。
                            tokio::select! {result=forward=>result,result=backward=>result}
                        });
                    }
                }
            }
            workers.abort_all();
            while workers.join_next().await.is_some() {}
        });
        Self {
            port,
            captured_packet,
            release,
            stop: Some(stop),
            owner,
        }
    }
    /// 无参数；返回原 QUIT 是否已完整截留，不证明服务端已关闭。
    pub fn captured(&self) -> bool {
        self.captured_packet
            .lock()
            .expect("test capture record")
            .is_some()
    }
    /// 无参数；返回实际原包副本，用于核对没有重写。
    pub fn captured_packet(&self) -> Option<Vec<u8>> {
        self.captured_packet
            .lock()
            .expect("test capture record")
            .clone()
    }
    /// 无参数；释放同一原包屏障，不重建连接。
    pub fn release(&self) {
        self.release.notify_one();
    }
    /// 消费夹具；停止接纳并等待拥有的任务回收，返回空值。
    pub async fn shutdown(mut self) {
        if let Some(stop) = self.stop.take() {
            let _ = stop.send(());
        }
        let _ = (&mut self.owner).await;
    }
}
impl Drop for MySqlQuitProxy {
    fn drop(&mut self) {
        if let Some(stop) = self.stop.take() {
            let _ = stop.send(());
        }
    }
}
