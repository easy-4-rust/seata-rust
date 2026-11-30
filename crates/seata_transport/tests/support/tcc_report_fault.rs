#![allow(clippy::unwrap_used, dead_code)]
use sha2::{Digest, Sha256};
use std::{
    fmt::Write as FormatWrite,
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        Mutex,
    },
    time::Duration,
};
type ReportKey = (u64, i32, String, i64, String, String);

/// 原 TCC Registered 报告的单次故障控制，仅持有/丢弃关联原帧。
/// 对应 Java: io.seata.server.coordinator.AbstractCore#branchReport（测试故障控制扩展）。
pub(super) struct TccReportFault {
    mode: String,
    directory: PathBuf,
    key: Mutex<Option<ReportKey>>,
    dropped: Mutex<Vec<u64>>,
    gated: AtomicBool,
}
impl TccReportFault {
    /// 参数为受控故障名与独占目录；返回不会修改原业务消息的故障规则。
    pub(super) fn new(mode: &str, directory: PathBuf) -> Self {
        assert!(matches!(
            mode,
            "report_lost" | "report_cancel" | "report_reject"
        ));
        assert!(directory.is_absolute());
        #[cfg(windows)]
        assert!(directory.starts_with("D:/") || directory.starts_with("E:/"));
        #[cfg(not(windows))]
        assert!(directory.starts_with("/seata-owned-runtime"));
        Self {
            mode: mode.into(),
            directory,
            key: Mutex::new(None),
            dropped: Mutex::new(vec![]),
            gated: AtomicBool::new(false),
        }
    }
    /// 无参数；仅在显式环境配置存在时创建规则，默认 TLS 夹具不注入故障。
    pub(super) fn configured() -> Option<Self> {
        let mode = std::env::var("SEATA_TCC_REPORT_FAULT").ok()?;
        Some(Self::new(
            &mode,
            PathBuf::from(std::env::var_os("SEATA_TCC_REPORT_CONTROL_DIR").unwrap()),
        ))
    }
    fn hex(bytes: &[u8]) -> String {
        let mut out = String::with_capacity(bytes.len() * 2);
        for byte in bytes {
            write!(&mut out, "{byte:02x}").unwrap();
        }
        out
    }
    fn quote(value: &str) -> String {
        let mut out = String::from("\"");
        for ch in value.chars() {
            match ch {
                '"' => out.push_str("\\\""),
                '\\' => out.push_str("\\\\"),
                '\n' => out.push_str("\\n"),
                '\r' => out.push_str("\\r"),
                '\t' => out.push_str("\\t"),
                c if c < ' ' => write!(&mut out, "\\u{:04x}", u32::from(c)).unwrap(),
                c => out.push(c),
            }
        }
        out.push('"');
        out
    }
    fn save(&self, name: &str, value: &str) {
        let target = self.directory.join(name);
        let temporary = target.with_extension("tmp");
        std::fs::write(&temporary, value.as_bytes()).unwrap();
        std::fs::rename(temporary, target).unwrap();
    }
    fn text(frame: &[u8], at: &mut usize, width: usize) -> String {
        let mut length = [0u8; 4];
        length[4 - width..].copy_from_slice(&frame[*at..*at + width]);
        *at += width;
        let length = u32::from_be_bytes(length) as usize;
        let value = std::str::from_utf8(&frame[*at..*at + length])
            .unwrap()
            .to_owned();
        *at += length;
        value
    }
    async fn release(&self, name: &str) {
        let deadline = tokio::time::Instant::now() + Duration::from_secs(20);
        while !self.directory.join(name).is_file() {
            assert!(
                tokio::time::Instant::now() < deadline,
                "owned report gate deadline"
            );
            tokio::time::sleep(Duration::from_millis(5)).await;
        }
    }
    /// 参数为原连接、方向和完整帧；返回是否原字节转发、是否同步退休双向连接。
    pub(super) async fn before_frame(
        &self,
        connection: u64,
        to_tc: bool,
        frame: &[u8],
    ) -> (bool, bool) {
        let head = usize::from(u16::from_be_bytes(frame[7..9].try_into().unwrap()));
        if frame.len() == head {
            return (true, false);
        }
        let code = u16::from_be_bytes(frame[head..head + 2].try_into().unwrap());
        let id = i32::from_be_bytes(frame[12..16].try_into().unwrap());
        if to_tc && code == 13 {
            let fresh = {
                let mut key = self.key.lock().unwrap();
                if key.is_some() {
                    false
                } else {
                    let mut at = head + 2;
                    let xid = Self::text(frame, &mut at, 2);
                    let branch = i64::from_be_bytes(frame[at..at + 8].try_into().unwrap());
                    at += 8;
                    assert_eq!(frame[at], 1);
                    at += 1;
                    let _resource = Self::text(frame, &mut at, 2);
                    let app = Self::text(frame, &mut at, 4);
                    assert_eq!(frame[at], 1);
                    assert_eq!(at + 1, frame.len());
                    *key = Some((
                        connection,
                        id,
                        xid,
                        branch,
                        app,
                        Self::hex(&Sha256::digest(frame)),
                    ));
                    true
                }
            };
            if fresh && self.mode == "report_reject" {
                let key = self.key.lock().unwrap().clone().unwrap();
                self.gated.store(true, Ordering::Release);
                self.save("report-request-held.json",&format!(r#"{{"connection":{connection},"request_id":{id},"frame_hex":"{}","sha256":"{}","xid":{},"branch_id":"{}","application_data":{}}}"#,Self::hex(frame),key.5,Self::quote(&key.2),key.3,Self::quote(&key.4)));
                self.release("release-report-request").await;
            }
            return (true, false);
        }
        let key = self.key.lock().unwrap().clone();
        if !to_tc
            && code == 14
            && key
                .as_ref()
                .is_some_and(|key| key.0 == connection && key.1 == id)
            && self.mode != "report_reject"
        {
            assert_eq!(
                frame[head + 2],
                1,
                "fault requires original successful response"
            );
            if self.mode == "report_cancel" {
                let key = key.unwrap();
                self.save("report-held.json",&format!(r#"{{"connection":{connection},"request_id":{id},"frame_hex":"{}","xid":{},"branch_id":"{}","application_data":{},"request_frame_sha256":"{}"}}"#,Self::hex(frame),Self::quote(&key.2),key.3,Self::quote(&key.4),key.5));
                self.release("release-report").await;
            }
            self.dropped.lock().unwrap().push(connection);
            return (false, true);
        }
        (true, false)
    }
    /// 参数为已成功转发原帧的连接/方向；明确拒绝只记录原 TC 回执，不制造响应。
    pub(super) fn after_frame(&self, connection: u64, to_tc: bool, frame: &[u8]) {
        if self.mode != "report_reject" || to_tc {
            return;
        }
        let head = usize::from(u16::from_be_bytes(frame[7..9].try_into().unwrap()));
        if frame.len() == head || frame[head..head + 2] != [0, 14] {
            return;
        }
        let id = i32::from_be_bytes(frame[12..16].try_into().unwrap());
        let key = self.key.lock().unwrap().clone();
        if key.is_some_and(|key| key.0 == connection && key.1 == id) {
            self.save("report-response-observed.json",&format!(r#"{{"connection":{connection},"request_id":{id},"frame_hex":"{}","sha256":"{}","result":{},"error":{}}}"#,Self::hex(frame),Self::hex(&Sha256::digest(frame)),frame[head+2],frame.last().unwrap()));
        }
    }
    /// 无参数；返回真实丢弃/门闩计数与旧连接标识，供独立原帧复核。
    pub(super) fn summary_json(&self) -> String {
        let closed = self.dropped.lock().unwrap();
        let values = closed
            .iter()
            .map(u64::to_string)
            .collect::<Vec<_>>()
            .join(",");
        format!(
            r#"{{"fault":"{}","report_responses_dropped":{},"old_connections_closed":[{}],"requests_gated":{}}}"#,
            self.mode,
            closed.len(),
            values,
            u8::from(self.gated.load(Ordering::Acquire))
        )
    }
}
