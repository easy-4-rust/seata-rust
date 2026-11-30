use crate::HostError;
use std::io::Read;
#[cfg(not(any(unix, windows)))]
use std::{future::Future, pin::Pin};
use tokio::sync::oneshot;

/// 进程边界的信号及显式有界 stdin 停止源，不向业务层注入全局退出。
/// 对应 Java: 服务容器停止钩子职责；Rust 进程控制扩展。
pub struct ProcessControl {
    #[cfg(not(any(unix, windows)))]
    interrupt: Pin<Box<dyn Future<Output = Result<(), std::io::Error>> + Send>>,
    #[cfg(windows)]
    interrupt: tokio::signal::windows::CtrlC,
    #[cfg(unix)]
    interrupt: tokio::signal::unix::Signal,
    stdin: Option<oneshot::Receiver<Result<(), HostError>>>,
    #[cfg(unix)]
    terminate: tokio::signal::unix::Signal,
    #[cfg(windows)]
    terminate: tokio::signal::windows::CtrlBreak,
}
impl ProcessControl {
    /// 参数为是否显式接受 stdin 控制；返回进程控制源，读取线程不会阻塞运行时退出。
    /// 须在启用 signal 驱动的 Tokio 运行时内调用。返回前安装 Windows Ctrl-C/Ctrl-Break
    /// 或 Unix SIGINT/SIGTERM，保留首次等待前的事件；Drop 不恢复默认 OS 处理器。
    pub fn new(stdin_shutdown: bool) -> Result<Self, HostError> {
        let stdin = if stdin_shutdown {
            let (sender, receiver) = oneshot::channel();
            std::thread::Builder::new()
                .name("seata-host-control".into())
                .spawn(move || {
                    let _ = sender.send(read_control(std::io::stdin().lock()));
                })
                .map_err(|_| HostError::runtime("stdin_thread"))?;
            Some(receiver)
        } else {
            None
        };
        Ok(Self {
            #[cfg(not(any(unix, windows)))]
            interrupt: Box::pin(tokio::signal::ctrl_c()),
            #[cfg(windows)]
            interrupt: tokio::signal::windows::ctrl_c()
                .map_err(|_| HostError::runtime("signal_setup"))?,
            #[cfg(unix)]
            interrupt: tokio::signal::unix::signal(tokio::signal::unix::SignalKind::interrupt())
                .map_err(|_| HostError::runtime("signal_setup"))?,
            stdin,
            #[cfg(unix)]
            terminate: tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
                .map_err(|_| HostError::runtime("signal_setup"))?,
            #[cfg(windows)]
            terminate: tokio::signal::windows::ctrl_break()
                .map_err(|_| HostError::runtime("signal_setup"))?,
        })
    }
    /// 无参数；等待一个停止请求，非法 stdin 或信号错误仍由调用者清理拥有的资源。
    pub async fn wait(&mut self) -> Result<(), HostError> {
        #[cfg(any(unix, windows))]
        let interrupt = async {
            self.interrupt.recv().await.ok_or_else(|| {
                std::io::Error::new(std::io::ErrorKind::BrokenPipe, "interrupt stream closed")
            })
        };
        #[cfg(not(any(unix, windows)))]
        let interrupt = &mut self.interrupt;
        #[cfg(any(unix, windows))]
        let terminate = async {
            self.terminate.recv().await.ok_or_else(|| {
                std::io::Error::new(std::io::ErrorKind::BrokenPipe, "terminate stream closed")
            })
        };
        #[cfg(not(any(unix, windows)))]
        let terminate = std::future::pending::<Result<(), std::io::Error>>();
        tokio::select! {
            value=interrupt=>value.map_err(|_|HostError::runtime("signal_wait")),
            value=wait_stdin(&mut self.stdin)=>value,
            value=terminate=>value.map_err(|_|HostError::runtime("signal_wait")),
        }
    }
}
async fn wait_stdin(
    receiver: &mut Option<oneshot::Receiver<Result<(), HostError>>>,
) -> Result<(), HostError> {
    match receiver {
        Some(receiver) => receiver
            .await
            .map_err(|_| HostError::runtime("stdin_worker"))?,
        None => std::future::pending().await,
    }
}
fn read_control(mut input: impl Read) -> Result<(), HostError> {
    let mut line = Vec::with_capacity(10);
    for _ in 0..11 {
        let mut byte = [0];
        let count = input
            .read(&mut byte)
            .map_err(|_| HostError::runtime("stdin_read"))?;
        if count == 0 || byte[0] == b'\n' {
            return if (count == 0 && line.is_empty())
                || line == b"shutdown"
                || line == b"shutdown\r"
            {
                Ok(())
            } else {
                Err(HostError::usage())
            };
        }
        line.push(byte[0]);
    }
    Err(HostError::usage())
}

#[cfg(test)]
mod tests {
    use super::read_control;
    #[test]
    fn stdin_control_is_bounded_and_explicit() {
        for value in [
            &b""[..],
            &b"shutdown\n"[..],
            &b"shutdown\r\n"[..],
            &b"shutdown"[..],
        ] {
            assert!(read_control(value).is_ok());
        }
        for value in [
            &b"\n"[..],
            &b"replay\n"[..],
            &b"shutdownxxxxxxxxxxxx\n"[..],
            &b"\xff\n"[..],
        ] {
            assert!(read_control(value).is_err());
        }
    }
}
