//! 原 TCC 报告帧的关联、持有、丢弃与明确拒绝门闩回归。
#![cfg(feature = "tls")]
#![allow(clippy::unwrap_used)]
#[path = "support/tcc_report_fault.rs"]
mod tcc_report_fault;
use std::{
    path::PathBuf,
    sync::Arc,
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use tcc_report_fault::TccReportFault;

fn folder() -> PathBuf {
    let base = if cfg!(windows) {
        PathBuf::from("D:/codex-builds")
    } else {
        PathBuf::from("/seata-owned-runtime")
    };
    let path = base.join(format!(
        "tcc-report-fault-unit-{}-{}",
        std::process::id(),
        SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&path).unwrap();
    path
}
fn string(out: &mut Vec<u8>, value: &str, width: usize) {
    let length = (value.len() as u32).to_be_bytes();
    out.extend_from_slice(&length[4 - width..]);
    out.extend_from_slice(value.as_bytes());
}
fn frame(code: u16, body: &[u8]) -> Vec<u8> {
    let mut out = vec![
        0xda,
        0xda,
        1,
        0,
        0,
        0,
        0,
        0,
        16,
        if code == 13 { 0 } else { 1 },
        1,
        0,
        0,
        0,
        0,
        7,
    ];
    out.extend_from_slice(&code.to_be_bytes());
    out.extend_from_slice(body);
    let length = (out.len() as u32).to_be_bytes();
    out[3..7].copy_from_slice(&length);
    out
}
fn request() -> Vec<u8> {
    let mut body = vec![];
    string(&mut body, "127.0.0.1:8091:42", 2);
    body.extend_from_slice(&42i64.to_be_bytes());
    body.push(1);
    string(&mut body, "", 2);
    string(
        &mut body,
        r#"{"actionContext":{"id":2,"amount":9},"note":"\n"}"#,
        4,
    );
    body.push(1);
    frame(13, &body)
}
fn success() -> Vec<u8> {
    frame(14, &[1, 0])
}
async fn marker(path: &std::path::Path) {
    tokio::time::timeout(Duration::from_secs(2), async {
        while !path.is_file() {
            tokio::task::yield_now().await;
        }
    })
    .await
    .unwrap();
}
#[tokio::test]
async fn lost_response_requires_matching_original_request_and_acknowledgement() {
    let fault = TccReportFault::new("report_lost", folder());
    let report = request();
    assert_eq!(fault.before_frame(4, true, &report).await, (true, false));
    assert_eq!(
        fault.before_frame(5, false, &success()).await,
        (true, false)
    );
    let mut unmatched = success();
    unmatched[12..16].copy_from_slice(&8i32.to_be_bytes());
    assert_eq!(
        fault.before_frame(4, false, &unmatched).await,
        (true, false)
    );
    assert_eq!(
        fault.before_frame(4, false, &success()).await,
        (false, true)
    );
    assert!(fault
        .summary_json()
        .contains("\"report_responses_dropped\":1"));
}
#[tokio::test]
async fn cancellation_holds_real_success_until_external_release() {
    let dir = folder();
    let fault = Arc::new(TccReportFault::new("report_cancel", dir.clone()));
    let report = request();
    assert_eq!(fault.before_frame(4, true, &report).await, (true, false));
    let task = {
        let fault = fault.clone();
        tokio::spawn(async move { fault.before_frame(4, false, &success()).await })
    };
    marker(&dir.join("report-held.json")).await;
    assert!(!task.is_finished());
    let held = std::fs::read_to_string(dir.join("report-held.json")).unwrap();
    assert!(held.contains("request_frame_sha256") && held.contains("application_data"));
    std::fs::write(
        dir.join("release-report"),
        b"cancelled and physical connection retired",
    )
    .unwrap();
    assert_eq!(task.await.unwrap(), (false, true));
}
#[tokio::test]
async fn clear_rejection_gates_request_and_preserves_original_response() {
    let dir = folder();
    let fault = Arc::new(TccReportFault::new("report_reject", dir.clone()));
    let task = {
        let fault = fault.clone();
        tokio::spawn(async move { fault.before_frame(4, true, &request()).await })
    };
    marker(&dir.join("report-request-held.json")).await;
    assert!(!task.is_finished());
    std::fs::write(
        dir.join("release-report-request"),
        b"actual TC UPDATE revoked",
    )
    .unwrap();
    assert_eq!(task.await.unwrap(), (true, false));
    let mut body = vec![0];
    string(&mut body, "UPDATE command denied", 2);
    body.push(18);
    let response = frame(14, &body);
    assert_eq!(fault.before_frame(4, false, &response).await, (true, false));
    fault.after_frame(4, false, &response);
    let observed = std::fs::read_to_string(dir.join("report-response-observed.json")).unwrap();
    assert!(observed.contains("\"result\":0") && observed.contains("\"error\":18"));
    assert!(fault
        .summary_json()
        .contains("\"report_responses_dropped\":0"));
}
