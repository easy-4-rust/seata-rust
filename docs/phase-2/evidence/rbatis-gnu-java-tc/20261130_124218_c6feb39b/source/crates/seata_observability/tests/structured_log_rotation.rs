//! 显式新目录上的真实分段、留存、碰撞及确认前缀。
#![cfg(feature = "structured_log_file")]
#![allow(clippy::unwrap_used)]
use seata_observability::{
    StructuredLogConfig, StructuredLogFileConfig, StructuredLogFileError,
    StructuredLogFileShutdown, StructuredLogFileSink, StructuredLogFileStage,
    StructuredLogRotationConfig, StructuredLogSubscriber,
};
use std::{
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
    time::Duration,
};

fn directory() -> PathBuf {
    static NEXT: AtomicU64 = AtomicU64::new(0);
    let root = std::env::var_os("SEATA_ROTATION_TEST_ROOT")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("D:/Temp"));
    root.join(format!(
        "seata-rotation-{}-{}",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ))
}
fn config(bytes: u64) -> StructuredLogFileConfig {
    StructuredLogFileConfig::new(bytes, 64, Duration::from_secs(60)).unwrap()
}
fn segment(root: &std::path::Path, index: u64) -> PathBuf {
    root.join(format!("segment-{index:020}.jsonl"))
}
fn emit(subscriber: &StructuredLogSubscriber, id: i32) {
    tracing::subscriber::with_default(subscriber.clone(), || {
        tracing::info!(target:"seata_tm::rpc",operation="Status",xid="tc:rotation",request_id=id,outcome="response","tm_rpc_outcome");
    });
}
async fn first_written(sink: &StructuredLogFileSink) {
    tokio::time::timeout(Duration::from_secs(5), async {
        while sink.progress().written_records != 1 {
            tokio::task::yield_now().await;
        }
    })
    .await
    .unwrap();
}

#[tokio::test]
async fn rotation_keeps_bounded_complete_suffix_and_cumulative_sync() {
    let root = directory();
    let (subscriber, receiver, sampler) =
        StructuredLogSubscriber::channel(StructuredLogConfig::new(32, 4096).unwrap());
    let mut sink = StructuredLogFileSink::start_rotating(
        receiver,
        &root,
        config(512),
        StructuredLogRotationConfig::new(3).unwrap(),
    )
    .unwrap();
    for id in 1..=24 {
        emit(&subscriber, id);
    }
    assert_eq!(sampler.snapshot().accepted, 24);
    let result = sink.shutdown(Duration::from_secs(5)).await.unwrap();
    let StructuredLogFileShutdown::Complete(report) = result else {
        panic!("original worker not drained")
    };
    assert_eq!(report.received_records, 24);
    assert_eq!(report.written_records, 24);
    assert_eq!(report.synchronized_records, 24);
    let mut files = std::fs::read_dir(&root)
        .unwrap()
        .map(|x| x.unwrap().path())
        .collect::<Vec<_>>();
    files.sort();
    assert_eq!(files.len(), 3, "retention bound exceeded");
    let mut ids = Vec::new();
    let mut retained_bytes = 0;
    for path in files {
        let bytes = std::fs::read(&path).unwrap();
        assert!(!bytes.is_empty() && bytes.ends_with(b"\n") && bytes.len() <= 512);
        retained_bytes += bytes.len() as u64;
        for line in bytes.split(|b| *b == b'\n').filter(|x| !x.is_empty()) {
            let v: serde_json::Value = serde_json::from_slice(line).unwrap();
            assert_eq!(v["fields"]["xid"], "tc:rotation");
            ids.push(
                v["fields"]["request_id"]
                    .as_str()
                    .unwrap()
                    .parse::<i64>()
                    .unwrap(),
            );
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(
                std::fs::metadata(path).unwrap().permissions().mode() & 0o777,
                0o600
            );
        }
    }
    assert_eq!(ids.last(), Some(&24));
    assert!(ids.first().unwrap() > &1 && ids.windows(2).all(|w| w[1] == w[0] + 1));
    assert!(report.written_bytes > retained_bytes && report.sync_operations >= 3);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        assert_eq!(
            std::fs::metadata(root).unwrap().permissions().mode() & 0o777,
            0o700
        );
    }
}

#[tokio::test]
async fn future_segment_collision_preserves_old_prefix_and_foreign_bytes() {
    let root = directory();
    let (sub, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    let mut sink = StructuredLogFileSink::start_rotating(
        rx,
        &root,
        config(256),
        StructuredLogRotationConfig::new(2).unwrap(),
    )
    .unwrap();
    emit(&sub, 1);
    first_written(&sink).await;
    let original = std::fs::read(segment(&root, 1)).unwrap();
    assert!(original.len() > 128 && original.len() <= 256);
    std::fs::write(segment(&root, 2), b"owned-fixture-collision\n").unwrap();
    emit(&sub, 2);
    let error = tokio::time::timeout(Duration::from_secs(5), sink.wait())
        .await
        .unwrap()
        .unwrap_err();
    assert!(
        matches!(error,StructuredLogFileError::Io{stage:StructuredLogFileStage::RotationOpen,progress,current_record_may_be_partial:false,..} if progress.written_records==1&&progress.synchronized_records==1)
    );
    assert_eq!(std::fs::read(segment(&root, 1)).unwrap(), original);
    assert_eq!(
        std::fs::read(segment(&root, 2)).unwrap(),
        b"owned-fixture-collision\n"
    );
}

#[tokio::test]
async fn retention_refuses_replaced_directory_and_stops_before_new_record() {
    let root = directory();
    let (sub, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    let mut sink = StructuredLogFileSink::start_rotating(
        rx,
        &root,
        config(256),
        StructuredLogRotationConfig::new(2).unwrap(),
    )
    .unwrap();
    emit(&sub, 1);
    emit(&sub, 2);
    tokio::time::timeout(Duration::from_secs(5), async {
        while sink.progress().written_records != 2 {
            tokio::task::yield_now().await;
        }
    })
    .await
    .unwrap();
    std::fs::remove_file(segment(&root, 1)).unwrap();
    std::fs::create_dir(segment(&root, 1)).unwrap();
    std::fs::write(segment(&root, 1).join("sentinel"), b"must-remain").unwrap();
    emit(&sub, 3);
    let error = tokio::time::timeout(Duration::from_secs(5), sink.wait())
        .await
        .unwrap()
        .unwrap_err();
    assert!(
        matches!(error,StructuredLogFileError::Io{stage:StructuredLogFileStage::Retention,progress,current_record_may_be_partial:false,..} if progress.written_records==2&&progress.synchronized_records==2)
    );
    assert_eq!(
        std::fs::read(segment(&root, 1).join("sentinel")).unwrap(),
        b"must-remain"
    );
    assert!(std::fs::read(segment(&root, 3)).unwrap().is_empty());
}

#[tokio::test]
async fn oversized_record_never_rotates_or_evicts() {
    let root = directory();
    let (sub, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    let mut sink = StructuredLogFileSink::start_rotating(
        rx,
        &root,
        config(1),
        StructuredLogRotationConfig::new(2).unwrap(),
    )
    .unwrap();
    emit(&sub, 1);
    assert!(
        matches!(sink.wait().await,Err(StructuredLogFileError::ByteLimit{progress}) if progress.written_records==0&&progress.received_records==1)
    );
    assert_eq!(std::fs::read_dir(root).unwrap().count(), 1);
}

#[tokio::test]
async fn invalid_or_existing_destination_never_overwrites() {
    assert!(StructuredLogRotationConfig::new(1).is_err());
    assert!(StructuredLogRotationConfig::new(65).is_err());
    let root = directory();
    let (_, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    assert!(StructuredLogFileSink::start_rotating(
        rx,
        &root,
        config(1_073_741_824),
        StructuredLogRotationConfig::new(2).unwrap()
    )
    .is_err());
    assert!(!root.exists());
    std::fs::create_dir(&root).unwrap();
    std::fs::write(root.join("foreign"), b"preserve").unwrap();
    let (_, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    assert!(StructuredLogFileSink::start_rotating(
        rx,
        &root,
        config(512),
        StructuredLogRotationConfig::new(2).unwrap()
    )
    .is_err());
    assert_eq!(std::fs::read(root.join("foreign")).unwrap(), b"preserve");
    assert_eq!(std::fs::read_dir(root).unwrap().count(), 1);
}

#[test]
fn no_runtime_never_creates_directory() {
    let root = directory();
    let (_, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    assert!(matches!(
        StructuredLogFileSink::start_rotating(
            rx,
            &root,
            config(512),
            StructuredLogRotationConfig::new(2).unwrap()
        ),
        Err(StructuredLogFileError::RuntimeRequired)
    ));
    assert!(!root.exists());
}

#[cfg(unix)]
#[tokio::test]
async fn existing_symlink_never_grants_target_ownership() {
    let target = directory();
    std::fs::create_dir(&target).unwrap();
    std::fs::write(target.join("sentinel"), b"foreign").unwrap();
    let link = directory();
    std::os::unix::fs::symlink(&target, &link).unwrap();
    let (_, rx, _) = StructuredLogSubscriber::channel(StructuredLogConfig::new(8, 4096).unwrap());
    assert!(StructuredLogFileSink::start_rotating(
        rx,
        &link,
        config(512),
        StructuredLogRotationConfig::new(2).unwrap()
    )
    .is_err());
    assert_eq!(std::fs::read(target.join("sentinel")).unwrap(), b"foreign");
    assert_eq!(std::fs::read_dir(target).unwrap().count(), 1);
}
