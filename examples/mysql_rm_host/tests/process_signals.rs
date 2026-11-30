//! 在首次等待之前送达真实 OS 事件，验证正常宿主停止控制的注册时机。
#![cfg(any(unix, windows))]
#![allow(clippy::unwrap_used)]
use seata_mysql_rm_host::ProcessControl;
use std::{
    path::PathBuf,
    time::{Duration, Instant},
};

#[tokio::test]
#[ignore = "owned controller delivers a real OS event before releasing first poll"]
async fn signal_before_first_wait_is_retained_and_wait_cancellation_is_safe() {
    let out = PathBuf::from(std::env::var("SEATA_PROCESS_SIGNAL_OUT").unwrap());
    let mut control = ProcessControl::new(false).unwrap();
    std::fs::write(
        out.join("ready.json"),
        format!(
            "{{\"pid\":{},\"first_wait_polled\":false}}",
            std::process::id()
        ),
    )
    .unwrap();
    // 外部控制器在放行文件之前发送信号；此处绝不轮询停止 future。
    let deadline = Instant::now() + Duration::from_secs(20);
    while !out.join("poll").exists() {
        assert!(
            Instant::now() < deadline,
            "controller did not release first wait"
        );
        std::thread::sleep(Duration::from_millis(10));
    }
    let received = tokio::time::timeout(Duration::from_secs(2), control.wait()).await;
    assert!(
        received.is_ok(),
        "signal delivered before first poll must be retained"
    );
    received.unwrap().unwrap();
    let mut cancelled = Box::pin(control.wait());
    let waker = std::task::Waker::noop();
    let mut context = std::task::Context::from_waker(waker);
    assert!(std::future::Future::poll(cancelled.as_mut(), &mut context).is_pending());
    drop(cancelled);
    std::fs::write(
        out.join("again"),
        b"cancelled wait; receiver is still owned",
    )
    .unwrap();
    tokio::time::timeout(Duration::from_secs(10), control.wait())
        .await
        .unwrap()
        .unwrap();
    std::fs::write(
        out.join("completed.json"),
        b"{\"received_before_first_poll\":true,\"cancelled_wait_reused\":true}",
    )
    .unwrap();
}
