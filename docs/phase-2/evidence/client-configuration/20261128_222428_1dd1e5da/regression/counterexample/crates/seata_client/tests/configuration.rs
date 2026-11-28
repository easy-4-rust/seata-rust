//! 配置文档必须完整校验，并在真实原生登记之后才发布启动成功。
#![cfg(feature = "config")]
#![allow(clippy::unwrap_used)]
mod support;
use seata_client::{ClientConfig, ClientReadinessError};
use seata_protocol::protocol::{RegisterRMResponse, RegisterTMResponse};
use seata_protocol::{BranchType, Message};
use seata_rm::{BranchIdentity, BranchPhase, BranchRecordState, FileBranchStore, ResourceCatalog};
use seata_transport::ResourceKey;
use serde_json::{json, Value};
use std::time::Duration;
use tokio::net::TcpListener;

fn document(listener: &TcpListener) -> Value {
    let mut value: Value = serde_json::from_str(include_str!("data/client_config.json")).unwrap();
    value["network"]["endpoint"] = json!(listener.local_addr().unwrap().to_string());
    value
}
fn parse(value: &Value) -> ClientConfig {
    ClientConfig::from_json(&serde_json::to_vec(value).unwrap()).unwrap()
}

#[test]
fn unknown_duplicate_trailing_and_inline_secrets_are_rejected_without_echoing_values() {
    #[cfg(feature = "tls")]
    assert!(ClientConfig::from_json(include_bytes!("../examples/client_config.json")).is_ok());
    #[cfg(not(feature = "tls"))]
    assert!(ClientConfig::from_json(include_bytes!("../examples/client_config.json")).is_err());
    let source = include_str!("data/client_config.json");
    let mut unknown: Value = serde_json::from_str(source).unwrap();
    unknown["private_key"] = json!("DO_NOT_LEAK_PRIVATE_MATERIAL");
    let mut nested: Value = serde_json::from_str(source).unwrap();
    nested["identity"]["extra_data"] = json!("DO_NOT_LEAK_PRIVATE_MATERIAL");
    for raw in [
        serde_json::to_vec(&unknown).unwrap(),
        serde_json::to_vec(&nested).unwrap(),
        source
            .replace(
                "\"schema_version\": 1",
                "\"schema_version\":1,\"schema_version\":1",
            )
            .into_bytes(),
        format!("{source}{{}}").into_bytes(),
        vec![b' '; 65537],
        vec![0xff],
        b"null".to_vec(),
    ] {
        let error = ClientConfig::from_json(&raw).unwrap_err();
        assert!(!format!("{error} {error:?}").contains("DO_NOT_LEAK_PRIVATE_MATERIAL"));
    }
    let config = ClientConfig::from_json(source.as_bytes()).unwrap();
    assert!(config.tm_enabled() && config.rm_enabled() && !config.requires_tls());
    assert!(!format!("{config:?}").contains("config-app-secret"));
    assert!(!format!(
        "{:?}",
        config
            .builder()
            .registration_extra_data("DO_NOT_LEAK_PRIVATE_MATERIAL".into())
    )
    .contains("DO_NOT_LEAK_PRIVATE_MATERIAL"));
}

#[tokio::test]
async fn invalid_budgets_identity_and_roles_fail_without_dialling() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let base = document(&listener);
    let mut cases = Vec::new();
    for (section, field, bad) in [
        ("network", "maximum_connections", json!(0)),
        ("network", "maximum_connections", json!(1025)),
        ("network", "maximum_inbound", json!(0)),
        ("network", "maximum_inbound", json!(1025)),
        ("network", "maximum_pending", json!(0)),
        ("network", "connect_timeout_ms", json!(0)),
        ("network", "write_timeout_ms", json!(0)),
        ("network", "request_timeout_ms", json!(0)),
        ("network", "registration_timeout_ms", json!(0)),
        ("network", "reconnect_initial_ms", json!(100)),
        ("network", "reconnect_stable_ms", json!(0)),
        ("network", "endpoint", json!("0.0.0.0:8091")),
        ("network", "endpoint", json!("[::]:8091")),
        ("network", "endpoint", json!("127.0.0.1:0")),
        ("network", "endpoint", json!("example.test:8091")),
        (
            "network",
            "idle",
            json!({"writer_idle_ms":20,"reader_idle_ms":20}),
        ),
        ("identity", "application_id", json!("  ")),
        ("identity", "transaction_service_group", json!("bad\nfield")),
        ("frames", "maximum_frame_bytes", json!(15)),
        ("frames", "maximum_head_bytes", json!(32768)),
        ("frames", "maximum_payload_nodes", json!(0)),
        ("frames", "maximum_payload_bytes", json!(0)),
        ("frames", "maximum_batch_children", json!(32768)),
        ("frames", "maximum_nesting_depth", json!(65)),
        ("callbacks", "timeout_ms", json!(0)),
        ("callbacks", "maximum_workers", json!(4097)),
        ("callbacks", "maximum_batch", json!(257)),
        ("network", "request_timeout_ms", json!(-1)),
        ("network", "request_timeout_ms", json!(1.5)),
    ] {
        let mut value = base.clone();
        value[section][field] = bad;
        cases.push(value);
    }
    for (field, bad) in [
        ("schema_version", json!(2)),
        ("roles", json!("automatic")),
        ("transport", json!("auto")),
        ("startup_timeout_ms", json!(0)),
    ] {
        let mut value = base.clone();
        value[field] = bad;
        cases.push(value);
    }
    for case in cases {
        assert!(ClientConfig::from_json(&serde_json::to_vec(&case).unwrap()).is_err());
    }
    assert!(
        tokio::time::timeout(Duration::from_millis(40), listener.accept())
            .await
            .is_err()
    );
}

#[tokio::test]
async fn role_assets_are_required_and_extraneous_assets_rejected_before_dial() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let base = document(&listener);
    assert!(parse(&base)
        .builder()
        .start()
        .await
        .unwrap_err()
        .readiness_error()
        .is_none());
    let mut tm = base.clone();
    tm["roles"] = json!("tm");
    assert!(parse(&tm)
        .builder()
        .registration_extra_data("private-credential".repeat(3000))
        .start()
        .await
        .is_err());
    let (path, store) = support::journal().await;
    assert!(parse(&tm)
        .builder()
        .resources(ResourceCatalog::new(4, 4096).unwrap(), store)
        .start()
        .await
        .is_err());
    drop(
        FileBranchStore::open(path.clone(), support::options())
            .await
            .unwrap(),
    );
    std::fs::remove_file(path).unwrap();
    let mut tls = tm;
    tls["transport"] = json!("mutual_tls");
    #[cfg(feature = "tls")]
    assert!(parse(&tls).builder().start().await.is_err());
    #[cfg(not(feature = "tls"))]
    assert!(ClientConfig::from_json(&serde_json::to_vec(&tls).unwrap()).is_err());
    assert!(
        tokio::time::timeout(Duration::from_millis(40), listener.accept())
            .await
            .is_err()
    );
}

#[tokio::test]
async fn configured_start_waits_for_both_native_acknowledgements_and_preserves_identity() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let (path, store) = support::journal().await;
    let builder = parse(&document(&listener))
        .builder()
        .resources(ResourceCatalog::new(4, 4096).unwrap(), store)
        .registration_extra_data("credential-secret".into())
        .launcher_stop_scope([7; 32]);
    let start = tokio::spawn(builder.start());
    let mut streams = Vec::new();
    let mut tm = None;
    for _ in 0..2 {
        let (mut socket, _) = listener.accept().await.unwrap();
        let frame = support::peer::read(&mut socket).await;
        match frame.body.unwrap() {
            Message::RegisterTMRequest(r) => {
                assert_eq!(r.application_id, "config-app-secret");
                assert_eq!(r.transaction_service_group, "config-group-secret");
                assert_eq!(r.extra_data, "credential-secret");
                tm = Some((socket, frame.id));
            }
            Message::RegisterRMRequest(r) => {
                assert_eq!(r.application_id.as_deref(), Some("config-app-secret"));
                assert_eq!(r.extra_data.as_deref(), Some("credential-secret"));
                support::peer::write(
                    &mut socket,
                    support::peer::reply(
                        frame.id,
                        Message::RegisterRMResponse(RegisterRMResponse {
                            identified: true,
                            wire_version: None,
                        }),
                    ),
                )
                .await;
                streams.push(socket);
            }
            other => panic!("unexpected registration: {other:?}"),
        }
    }
    tokio::time::sleep(Duration::from_millis(20)).await;
    assert!(!start.is_finished());
    let (mut socket, id) = tm.unwrap();
    support::peer::write(
        &mut socket,
        support::peer::reply(
            id,
            Message::RegisterTMResponse(RegisterTMResponse {
                identified: true,
                wire_version: None,
            }),
        ),
    )
    .await;
    streams.push(socket);
    let client = start.await.unwrap().unwrap();
    assert!(client.readiness().is_ready());
    assert_eq!(
        client.transaction_manager().unwrap().owner_stop_scope(),
        Some(&[7; 32])
    );
    let sampler = client.readiness_sampler();
    client.shutdown().await.unwrap();
    assert!(sampler.snapshot().is_closed());
    drop(streams);
    drop(
        FileBranchStore::open(path.clone(), support::options())
            .await
            .unwrap(),
    );
    std::fs::remove_file(path).unwrap();
}

fn identity() -> BranchIdentity {
    BranchIdentity::new(
        "tc:1".into(),
        1,
        ResourceKey::new(BranchType::At, "mysql://resource".into()).unwrap(),
        None,
    )
    .unwrap()
}

#[tokio::test]
async fn readiness_timeout_keeps_original_failure_and_bounded_cleanup_failure() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let mut doc = document(&listener);
    doc["startup_timeout_ms"] = json!(20);
    doc["callbacks"]["timeout_ms"] = json!(20);
    let (path, store) = support::journal().await;
    let mut lease = store
        .lease(identity(), BranchPhase::Rollback)
        .await
        .unwrap();
    lease.mark_pending().await.unwrap();
    let error = tokio::time::timeout(
        Duration::from_secs(2),
        parse(&doc)
            .builder()
            .resources(ResourceCatalog::new(4, 4096).unwrap(), store)
            .start(),
    )
    .await
    .unwrap()
    .unwrap_err();
    assert!(matches!(
        error.readiness_error(),
        Some(ClientReadinessError::TimedOut { .. })
    ));
    assert!(error.shutdown_error().unwrap().rm_error().is_some());
    drop(lease);
    let reopened = FileBranchStore::open(path.clone(), support::options())
        .await
        .unwrap();
    assert_eq!(
        reopened
            .lease(identity(), BranchPhase::Rollback)
            .await
            .unwrap()
            .state(),
        Some(BranchRecordState::Pending)
    );
    drop(reopened);
    std::fs::remove_file(path).unwrap();
}

#[tokio::test]
async fn cancelling_configured_start_releases_journal_and_keeps_pending() {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let (path, store) = support::journal().await;
    let mut lease = store
        .lease(identity(), BranchPhase::Rollback)
        .await
        .unwrap();
    lease.mark_pending().await.unwrap();
    drop(lease);
    let builder = parse(&document(&listener))
        .builder()
        .resources(ResourceCatalog::new(4, 4096).unwrap(), store);
    assert!(
        tokio::time::timeout(Duration::from_millis(20), builder.start())
            .await
            .is_err()
    );
    let reopened = tokio::time::timeout(Duration::from_secs(2), async {
        loop {
            match FileBranchStore::open(path.clone(), support::options()).await {
                Ok(store) => break store,
                Err(_) => tokio::task::yield_now().await,
            }
        }
    })
    .await
    .unwrap();
    assert_eq!(
        reopened
            .lease(identity(), BranchPhase::Rollback)
            .await
            .unwrap()
            .state(),
        Some(BranchRecordState::Pending)
    );
    drop(reopened);
    std::fs::remove_file(path).unwrap();
}

#[tokio::test]
async fn single_role_documents_register_only_the_requested_role() {
    for role in ["tm", "rm"] {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let mut doc = document(&listener);
        doc["roles"] = json!(role);
        let mut builder = parse(&doc).builder();
        let mut path = None;
        if role == "rm" {
            let (file, store) = support::journal().await;
            path = Some(file);
            builder = builder.resources(ResourceCatalog::new(4, 4096).unwrap(), store);
        }
        let start = tokio::spawn(builder.start());
        let (mut socket, _) = listener.accept().await.unwrap();
        let frame = support::peer::read(&mut socket).await;
        let response = match frame.body.unwrap() {
            Message::RegisterTMRequest(_) => {
                assert_eq!(role, "tm");
                Message::RegisterTMResponse(RegisterTMResponse {
                    identified: true,
                    wire_version: None,
                })
            }
            Message::RegisterRMRequest(_) => {
                assert_eq!(role, "rm");
                Message::RegisterRMResponse(RegisterRMResponse {
                    identified: true,
                    wire_version: None,
                })
            }
            other => panic!("unexpected single-role frame: {other:?}"),
        };
        support::peer::write(&mut socket, support::peer::reply(frame.id, response)).await;
        let client = start.await.unwrap().unwrap();
        assert!(client.readiness().is_ready());
        assert_eq!(client.transaction_manager().is_some(), role == "tm");
        assert_eq!(client.resource_manager().is_some(), role == "rm");
        client.shutdown().await.unwrap();
        if let Some(path) = path {
            drop(
                FileBranchStore::open(path.clone(), support::options())
                    .await
                    .unwrap(),
            );
            std::fs::remove_file(path).unwrap();
        }
    }
}
