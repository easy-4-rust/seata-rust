//! 同一稳定实例的显式共享授权、独立激活及资源目录代际。
#![allow(clippy::unwrap_used)]
#[allow(dead_code)]
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
mod peer;
use seata_protocol::protocol::{RegisterRMRequest, RegisterTMRequest};
use seata_protocol::transaction::{
    BranchRegisterRequest, GlobalLockQueryRequest, GlobalStatusRequest,
};
use seata_protocol::{BranchType, Message, RequestType, ResultCode};
use seata_server::{
    MySqlTransactionStore, TcAccessPolicy, TcCredential, TcRole, TcServer, TcServerConfig,
    TransactionStore,
};
use seata_transport::ResourceKey;
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{net::SocketAddr, sync::Arc, time::Duration};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::watch,
};

const SECRET: &str = "owned-shared-identity-secret";
const OTHER: &str = "owned-other-identity-secret";
const FIRST: &str = "mysql://shared-one";
const SECOND: &str = "mysql://shared-two";
fn tm(secret: &str) -> Message {
    Message::RegisterTMRequest(RegisterTMRequest {
        version: "1.1.0".into(),
        application_id: "shared-app".into(),
        transaction_service_group: "shared-group".into(),
        extra_data: secret.into(),
    })
}
fn rm(resource: &str) -> Message {
    Message::RegisterRMRequest(RegisterRMRequest {
        version: "1.5.2".into(),
        application_id: Some("shared-app".into()),
        transaction_service_group: "shared-group".into(),
        extra_data: Some(SECRET.into()),
        resource_ids: Some(resource.into()),
    })
}
async fn request(socket: &mut TcpStream, id: i32, message: Message) -> Message {
    let mut frame = peer::reply(id, message);
    frame.message_type = RequestType::RequestSync;
    peer::write(socket, frame).await;
    let reply = peer::read(socket).await;
    assert_eq!(reply.id, id);
    reply.body.unwrap()
}
async fn register(socket: &mut TcpStream, id: i32, message: Message, accepted: bool) {
    match request(socket, id, message).await {
        Message::RegisterTMResponse(reply) => assert_eq!(reply.identified, accepted),
        Message::RegisterRMResponse(reply) => assert_eq!(reply.identified, accepted),
        _ => panic!("wrong registration family"),
    }
}
async fn begin(socket: &mut TcpStream, id: i32, accepted: bool) -> Option<String> {
    match request(socket, id, peer::begin("shared-activation")).await {
        Message::GlobalBeginResponse(reply) => {
            assert_eq!(reply.response.result_code == ResultCode::Success, accepted);
            reply.xid
        }
        _ => panic!("wrong begin family"),
    }
}
async fn lock(socket: &mut TcpStream, id: i32, xid: &str, resource: &str, accepted: bool) {
    let message = Message::GlobalLockQueryRequest(GlobalLockQueryRequest {
        xid: Some(xid.into()),
        branch_type: BranchType::At,
        resource_id: Some(resource.into()),
        lock_key: Some("orders:1".into()),
        application_data: None,
    });
    match request(socket, id, message).await {
        Message::GlobalLockQueryResponse(reply) => {
            assert_eq!(reply.response.result_code == ResultCode::Success, accepted);
            assert_eq!(reply.lockable, accepted);
        }
        _ => panic!("wrong lock family"),
    }
}
async fn socket(address: SocketAddr) -> TcpStream {
    TcpStream::connect(address).await.unwrap()
}

#[test]
fn shared_authorization_cannot_be_added_to_an_empty_tm_resource_grant() {
    let credential = TcCredential::new(
        "app".into(),
        "group".into(),
        "instance".into(),
        TcRole::Tm,
        SECRET.into(),
        vec![],
    )
    .unwrap();
    assert!(credential.with_tm_role().is_err());
}

#[tokio::test]
#[ignore = "requires exclusively owned MySQL and fresh native TC sockets"]
async fn shared_identity_activates_roles_resources_and_preserves_route_generations() {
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
    let shared = TcCredential::new(
        "shared-app".into(),
        "shared-group".into(),
        "shared-instance".into(),
        TcRole::Rm,
        SECRET.into(),
        vec![
            ResourceKey::new(BranchType::At, FIRST.into()).unwrap(),
            ResourceKey::new(BranchType::At, SECOND.into()).unwrap(),
        ],
    )
    .unwrap()
    .with_tm_role()
    .unwrap();
    let other = TcCredential::new(
        "shared-app".into(),
        "shared-group".into(),
        "other-instance".into(),
        TcRole::Tm,
        OTHER.into(),
        vec![],
    )
    .unwrap();
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let store = MySqlTransactionStore::new(pool.clone());
    let server = Arc::new(
        TcServer::new(
            TcServerConfig::new(address, peer::config(8), 8, 64, Duration::from_secs(2)).unwrap(),
            store.clone(),
            TcAccessPolicy::new(vec![shared, other]).unwrap(),
        )
        .unwrap(),
    );
    let (stop, stopped) = watch::channel(false);
    let serving = server.clone();
    let task = tokio::spawn(async move { serving.serve(listener, stopped).await });
    // 先 RM 后 TM：资源可登记，TM 能力必须等待自己的注册。
    let mut first = socket(address).await;
    register(&mut first, 1, rm(FIRST), true).await;
    assert_eq!(server.registered_channels().unwrap(), 1);
    assert!(begin(&mut first, 2, false).await.is_none());
    register(&mut first, 3, tm(SECRET), true).await;
    assert_eq!(server.registered_channels().unwrap(), 1);
    let xid = begin(&mut first, 4, true).await.unwrap();
    lock(&mut first, 5, &xid, SECOND, false).await;
    register(&mut first, 6, rm(SECOND), true).await;
    register(&mut first, 7, rm(FIRST), true).await;
    assert_eq!(server.registered_channels().unwrap(), 2);
    lock(&mut first, 8, &xid, SECOND, true).await;
    let branch = request(
        &mut first,
        9,
        Message::BranchRegisterRequest(BranchRegisterRequest {
            xid: Some(xid.clone()),
            branch_type: BranchType::At,
            resource_id: Some(FIRST.into()),
            lock_key: Some("orders:1".into()),
            application_data: None,
        }),
    )
    .await;
    let Message::BranchRegisterResponse(branch) = branch else {
        panic!("wrong branch family")
    };
    assert_eq!(branch.response.result_code, ResultCode::Success);
    assert!(branch.branch_id > 0);
    assert_eq!(
        store.load_branches(&xid).await.unwrap()[0].client_id(),
        Some("shared-instance")
    );
    // 另一份有效凭据仍是另一身份，拒绝后清理本连接全部路由。
    register(&mut first, 10, tm(OTHER), false).await;
    peer::eof(&mut first).await;
    assert_eq!(server.registered_channels().unwrap(), 0);
    // 先 TM 后 RM：完整授权资源不能提前成为已登记资源。
    let mut second = socket(address).await;
    register(&mut second, 1, tm(SECRET), true).await;
    assert_eq!(server.registered_channels().unwrap(), 0);
    lock(&mut second, 2, &xid, FIRST, false).await;
    register(&mut second, 3, rm(FIRST), true).await;
    register(&mut second, 4, rm(SECOND), true).await;
    assert_eq!(server.registered_channels().unwrap(), 2);
    // 新代际只替换它重新登记的资源；旧代际退出不能删除新路由。
    let mut replacement = socket(address).await;
    register(&mut replacement, 1, rm(FIRST), true).await;
    assert!(begin(&mut replacement, 2, false).await.is_none());
    register(&mut replacement, 3, tm(SECRET), true).await;
    register(&mut second, 5, rm("mysql://not-authorized"), false).await;
    peer::eof(&mut second).await;
    assert_eq!(server.registered_channels().unwrap(), 1);
    lock(&mut replacement, 4, &xid, FIRST, true).await;
    lock(&mut replacement, 5, &xid, SECOND, false).await;
    let status = request(
        &mut replacement,
        6,
        Message::GlobalStatusRequest(GlobalStatusRequest {
            xid: Some(xid.clone()),
            extra_data: None,
        }),
    )
    .await;
    assert!(
        matches!(status, Message::GlobalStatusResponse(reply) if reply.response.result_code == ResultCode::Success)
    );
    register(&mut replacement, 7, tm("incorrect-shared-secret"), false).await;
    peer::eof(&mut replacement).await;
    assert_eq!(server.registered_channels().unwrap(), 0);
    let counts: (i64, i64, i64, i64) = sqlx::query_as("SELECT (SELECT COUNT(*) FROM seata_rs_tc_global_v1),(SELECT COUNT(*) FROM seata_rs_tc_branch_v1),(SELECT COUNT(*) FROM seata_rs_tc_row_lock_v1),(SELECT COUNT(*) FROM seata_rs_tc_lock_claim_v1)").fetch_one(&pool).await.unwrap();
    assert_eq!(counts, (1, 1, 1, 1));
    stop.send(true).unwrap();
    task.await.unwrap().unwrap();
    println!("TC_SHARED_IDENTITY_ACTIVATION_AND_GENERATIONS_VERIFIED xid={xid} branch_id={} globals=1 branches=1 locks=1 claims=1 routes=0", branch.branch_id);
}
