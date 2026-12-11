//! 原 Java 默认 AT 报告按持久分支授权，不扩大类型、拥有者或资源权限。
#![allow(clippy::unwrap_used)]
#[allow(dead_code)]
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
mod peer;
use seata_protocol::protocol::{RegisterRMRequest, RegisterTMRequest};
use seata_protocol::transaction::{BranchRegisterRequest, BranchReportRequest, GlobalBeginRequest};
use seata_protocol::{BranchStatus, BranchType, Message, RequestType, ResultCode};
use seata_server::{
    MySqlTransactionStore, TcAccessPolicy, TcCredential, TcRole, TcServer, TcServerConfig,
    TransactionStore,
};
use seata_transport::ResourceKey;
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{sync::Arc, time::Duration};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::watch,
};

const OWNER: &str = "owned-legacy-report-owner-secret";
const OTHER: &str = "owned-legacy-report-other-secret";
fn resources() -> Vec<ResourceKey> {
    [
        (BranchType::Tcc, "legacy-tcc"),
        (BranchType::Xa, "legacy-xa"),
        (BranchType::At, "legacy-at"),
    ]
    .into_iter()
    .map(|(kind, id)| ResourceKey::new(kind, id.into()).unwrap())
    .collect()
}
async fn request(socket: &mut TcpStream, id: i32, body: Message) -> Message {
    let mut frame = peer::reply(id, body);
    frame.message_type = RequestType::RequestSync;
    peer::write(socket, frame).await;
    let reply = peer::read(socket).await;
    assert_eq!(reply.id, id);
    reply.body.unwrap()
}
async fn rm(socket: &mut TcpStream, secret: &str) {
    for (index, resource) in ["legacy-tcc", "legacy-xa", "legacy-at"]
        .into_iter()
        .enumerate()
    {
        let reply = request(
            socket,
            index as i32 + 1,
            Message::RegisterRMRequest(RegisterRMRequest {
                version: "2.5.0".into(),
                application_id: Some("legacy-app".into()),
                transaction_service_group: "legacy-group".into(),
                extra_data: Some(secret.into()),
                resource_ids: Some(resource.into()),
            }),
        )
        .await;
        assert!(matches!(reply,Message::RegisterRMResponse(value) if value.identified));
    }
}

fn report(
    xid: &str,
    branch_id: i64,
    kind: BranchType,
    resource: Option<&str>,
    data: &str,
) -> Message {
    Message::BranchReportRequest(BranchReportRequest {
        xid: Some(xid.into()),
        branch_id,
        status: BranchStatus::Registered,
        resource_id: resource.map(str::to_owned),
        application_data: Some(data.into()),
        branch_type: kind,
    })
}
fn accepted(reply: Message) -> bool {
    match reply {
        Message::BranchReportResponse(value) => value.response.result_code == ResultCode::Success,
        _ => panic!("wrong report family"),
    }
}

#[tokio::test]
#[ignore = "requires exclusively owned fresh MySQL and native TC sockets"]
async fn legacy_java_report_uses_authorized_persisted_branch_identity() {
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(
            std::env::var("SEATA_TC_STORE_MYSQL_PORT")
                .unwrap()
                .parse()
                .unwrap(),
        )
        .username("root")
        .password(&std::env::var("SEATA_TC_STORE_PASSWORD").unwrap())
        .database("tc_store")
        .ssl_mode(MySqlSslMode::Disabled);
    let pool = MySqlPoolOptions::new()
        .max_connections(8)
        .connect_with(options)
        .await
        .unwrap();
    for ddl in [
        include_str!("../migrations/001_session_store.sql"),
        include_str!("../migrations/002_global_locks.sql"),
        include_str!("../migrations/003_retry_schedule.sql"),
        include_str!("../migrations/004_tc_ids.sql"),
    ] {
        sqlx::raw_sql(ddl).execute(&pool).await.unwrap();
    }
    let store = MySqlTransactionStore::new(pool.clone());
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let credentials = vec![
        TcCredential::new(
            "legacy-app".into(),
            "legacy-group".into(),
            "tm".into(),
            TcRole::Tm,
            OWNER.into(),
            vec![],
        )
        .unwrap(),
        TcCredential::new(
            "legacy-app".into(),
            "legacy-group".into(),
            "owner".into(),
            TcRole::Rm,
            OWNER.into(),
            resources(),
        )
        .unwrap(),
        TcCredential::new(
            "legacy-app".into(),
            "legacy-group".into(),
            "other".into(),
            TcRole::Rm,
            OTHER.into(),
            resources(),
        )
        .unwrap(),
    ];
    let server = Arc::new(
        TcServer::new(
            TcServerConfig::new(address, peer::config(8), 8, 128, Duration::from_secs(2)).unwrap(),
            store.clone(),
            TcAccessPolicy::new(credentials).unwrap(),
        )
        .unwrap(),
    );
    let (stop, stopped) = watch::channel(false);
    let serving = server.clone();
    let task = tokio::spawn(async move { serving.serve(listener, stopped).await });
    let mut tm = TcpStream::connect(address).await.unwrap();
    let reply = request(
        &mut tm,
        1,
        Message::RegisterTMRequest(RegisterTMRequest {
            version: "2.5.0".into(),
            application_id: "legacy-app".into(),
            transaction_service_group: "legacy-group".into(),
            extra_data: OWNER.into(),
        }),
    )
    .await;
    assert!(matches!(reply,Message::RegisterTMResponse(value) if value.identified));
    let mut owner = TcpStream::connect(address).await.unwrap();
    rm(&mut owner, OWNER).await;
    let mut other = TcpStream::connect(address).await.unwrap();
    rm(&mut other, OTHER).await;
    let mut id = 10;
    let mut accepted_reports = 0;
    let mut rejected_reports = 0;
    let mut stored_non_at = Vec::new();
    for (kind, resource) in [
        (BranchType::Tcc, "legacy-tcc"),
        (BranchType::Xa, "legacy-xa"),
        (BranchType::At, "legacy-at"),
    ] {
        id += 1;
        let reply = request(
            &mut tm,
            id,
            Message::GlobalBeginRequest(GlobalBeginRequest {
                timeout: 60000,
                transaction_name: Some("legacy-report-regression".into()),
            }),
        )
        .await;
        let xid = match reply {
            Message::GlobalBeginResponse(value) => {
                assert_eq!(value.response.result_code, ResultCode::Success);
                value.xid.unwrap()
            }
            _ => panic!("wrong begin family"),
        };
        id += 1;
        let reply = request(
            &mut owner,
            id,
            Message::BranchRegisterRequest(BranchRegisterRequest {
                xid: Some(xid.clone()),
                branch_type: kind,
                resource_id: Some(resource.into()),
                lock_key: if kind == BranchType::At {
                    Some("orders:1".into())
                } else {
                    None
                },
                application_data: Some("initial-context".into()),
            }),
        )
        .await;
        let branch_id = match reply {
            Message::BranchRegisterResponse(value) => {
                assert_eq!(value.response.result_code, ResultCode::Success);
                value.branch_id
            }
            _ => panic!("wrong branch family"),
        };
        let before = store.load_global(&xid).await.unwrap().unwrap().1;
        // 身份相同但模式、明确资源或拥有者不符时，持久会话必须保持原版本与上下文。
        let wrong_kind = if kind == BranchType::Xa {
            BranchType::Tcc
        } else {
            BranchType::Xa
        };
        for (wire_kind, wire_resource) in [
            (wrong_kind, None),
            (kind, Some("wrong-resource")),
            (BranchType::Saga, None),
        ] {
            id += 1;
            assert!(!accepted(
                request(
                    &mut owner,
                    id,
                    report(
                        &xid,
                        branch_id,
                        wire_kind,
                        wire_resource,
                        "rejected-context"
                    )
                )
                .await
            ));
            rejected_reports += 1;
        }
        id += 1;
        assert!(!accepted(
            request(
                &mut other,
                id,
                report(&xid, branch_id, BranchType::At, None, "foreign-context")
            )
            .await
        ));
        rejected_reports += 1;
        if kind != BranchType::At {
            id += 1;
            assert!(!accepted(
                request(
                    &mut owner,
                    id,
                    report(
                        &xid,
                        branch_id,
                        BranchType::At,
                        Some(resource),
                        "explicit-mismatch"
                    )
                )
                .await
            ));
            rejected_reports += 1;
        }
        assert_eq!(store.load_global(&xid).await.unwrap().unwrap().1, before);
        assert_eq!(
            store.load_branches(&xid).await.unwrap()[0].application_data(),
            Some("initial-context")
        );
        id += 1;
        assert!(accepted(
            request(
                &mut owner,
                id,
                report(&xid, branch_id, kind, Some(resource), "explicit-context")
            )
            .await
        ));
        accepted_reports += 1;
        id += 1;
        assert!(
            accepted(
                request(
                    &mut owner,
                    id,
                    report(
                        &xid,
                        branch_id,
                        BranchType::At,
                        None,
                        "legacy-updated-context"
                    )
                )
                .await
            ),
            "legacy default-AT report must follow the authorized stored branch"
        );
        accepted_reports += 1;
        let stored = store.load_branches(&xid).await.unwrap();
        assert_eq!(stored.len(), 1);
        assert_eq!(stored[0].branch_type(), kind);
        assert_eq!(stored[0].resource_id(), Some(resource));
        assert_eq!(stored[0].client_id(), Some("owner"));
        assert_eq!(stored[0].application_data(), Some("legacy-updated-context"));
        assert_eq!(
            store.load_global(&xid).await.unwrap().unwrap().1,
            before + 2
        );
        if kind != BranchType::At {
            stored_non_at.push((xid, branch_id, before + 2));
        }
    }
    // 同一凭据的新连接只登记AT资源，不能借旧AT默认值报告其未登记的TCC/XA分支。
    let mut limited = TcpStream::connect(address).await.unwrap();
    let reply = request(
        &mut limited,
        1,
        Message::RegisterRMRequest(RegisterRMRequest {
            version: "2.5.0".into(),
            application_id: Some("legacy-app".into()),
            transaction_service_group: "legacy-group".into(),
            extra_data: Some(OWNER.into()),
            resource_ids: Some("legacy-at".into()),
        }),
    )
    .await;
    assert!(matches!(reply,Message::RegisterRMResponse(value) if value.identified));
    for (xid, branch_id, revision) in stored_non_at {
        id += 1;
        assert!(!accepted(
            request(
                &mut limited,
                id,
                report(
                    &xid,
                    branch_id,
                    BranchType::At,
                    None,
                    "unregistered-context"
                )
            )
            .await
        ));
        rejected_reports += 1;
        assert_eq!(store.load_global(&xid).await.unwrap().unwrap().1, revision);
        assert_eq!(
            store.load_branches(&xid).await.unwrap()[0].application_data(),
            Some("legacy-updated-context")
        );
    }
    assert_eq!(accepted_reports, 6);
    assert_eq!(rejected_reports, 16);
    println!(
        "LEGACY_REPORT_GUARDS accepted={accepted_reports} rejected={rejected_reports} modes=3"
    );
    drop(limited);
    drop(tm);
    drop(owner);
    drop(other);
    stop.send(true).unwrap();
    task.await.unwrap().unwrap();
    pool.close().await;
}
