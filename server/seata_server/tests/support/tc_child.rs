#![allow(dead_code, clippy::unwrap_used)]
use std::{
    io::{BufRead, BufReader, Write},
    path::Path,
    process::{Child, Command, Stdio},
    sync::mpsc::{self, Receiver},
    time::{Duration, Instant},
};
/// 拥有被测真实进程，异常路径也终止子进程，防止遗留监听。
pub struct TcChild {
    child: Child,
    events: Receiver<serde_json::Value>,
}
impl TcChild {
    pub fn start(executable: &Path, config: &Path) -> Self {
        let mut command = Command::new(executable);
        command
            .args(["run"])
            .arg(config)
            .arg("--stdin-shutdown")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command.spawn().unwrap();
        let output = child.stdout.take().unwrap();
        let (sender, events) = mpsc::channel();
        std::thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else { break };
                let Ok(event) = serde_json::from_str(&line) else {
                    break;
                };
                if sender.send(event).is_err() {
                    break;
                }
            }
        });
        Self { child, events }
    }
    pub fn ready(&self) -> serde_json::Value {
        let event = self.events.recv_timeout(Duration::from_secs(10)).unwrap();
        assert_eq!(event["event"], "ready", "{event}");
        assert_eq!(event["pid"].as_u64().unwrap(), u64::from(self.child.id()));
        event
    }
    pub fn expect_failure(&mut self) {
        let event = self.events.recv_timeout(Duration::from_secs(6)).unwrap();
        assert_eq!(event["event"], "error", "{event}");
        let deadline = Instant::now() + Duration::from_secs(3);
        loop {
            if let Some(status) = self.child.try_wait().unwrap() {
                assert!(!status.success());
                break;
            }
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(10));
        }
    }
    #[cfg(unix)]
    pub fn stop_signal(&mut self, signal: &str) {
        assert!(["INT", "TERM"].contains(&signal));
        assert!(Command::new("/bin/sh")
            .args([
                "-c",
                "kill -s \"$1\" \"$2\"",
                "signal",
                signal,
                &self.child.id().to_string()
            ])
            .status()
            .unwrap()
            .success());
        self.wait_stopped();
    }
    #[cfg(unix)]
    pub fn kill_now(&mut self) {
        use std::os::unix::process::ExitStatusExt;
        self.child.kill().unwrap();
        assert_eq!(self.child.wait().unwrap().signal(), Some(9));
    }
    pub fn stop(&mut self) {
        self.child
            .stdin
            .take()
            .unwrap()
            .write_all(b"shutdown\n")
            .unwrap();
        self.wait_stopped();
    }
    fn wait_stopped(&mut self) {
        let event = self.events.recv_timeout(Duration::from_secs(6)).unwrap();
        assert_eq!(event["event"], "stopped", "{event}");
        let deadline = Instant::now() + Duration::from_secs(3);
        loop {
            if let Some(status) = self.child.try_wait().unwrap() {
                assert!(status.success());
                break;
            }
            assert!(Instant::now() < deadline, "process did not exit");
            std::thread::sleep(Duration::from_millis(10));
        }
    }
}
impl Drop for TcChild {
    fn drop(&mut self) {
        if self.child.try_wait().ok().flatten().is_none() {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}
