//! 原 SDK 异步注册不扩大身份、资源和普通 oneway 权限。
#![allow(clippy::unwrap_used)]
#[allow(dead_code)]
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
mod peer;
use seata_protocol::protocol::{RegisterRMRequest, RegisterTMRequest};
use seata_protocol::{BranchType, Message, RequestType, ResultCode};
use seata_server::{
    MySqlTransactionStore, TcAccessPolicy, TcCredential, TcRole, TcServer, TcServerConfig,
};
use seata_transport::ResourceKey;
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{net::SocketAddr, sync::Arc, time::Duration};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::watch,
};

const TM_SECRET: &str = "owned-async-tm-registration-secret";
const RM_SECRET: &str = "owned-async-rm-registration-secret";
fn tm(secret: &str) -> Message {
    Message::RegisterTMRequest(RegisterTMRequest {
        version: "2.1.0".into(),
        application_id: "async-tm".into(),
        transaction_service_group: "async-group".into(),
        extra_data: secret.into(),
    })
}
fn rm(resource: &str) -> Message {
    Message::RegisterRMRequest(RegisterRMRequest {
        version: "2.1.0".into(),
        application_id: Some("async-rm".into()),
        transaction_service_group: "async-group".into(),
        extra_data: Some(RM_SECRET.into()),
        resource_ids: Some(resource.into()),
    })
}
async fn send(socket: &mut TcpStream, id: i32, body: Message, envelope: RequestType) {
    let mut frame = peer::reply(id, body);
    frame.message_type = envelope;
    peer::write(socket, frame).await;
}
async fn identified(socket: &mut TcpStream, id: i32, expected: bool) {
    let reply = peer::read(socket).await;
    assert_eq!(reply.id, id);
    assert_eq!(reply.message_type, RequestType::Response);
    let actual = match reply.body.unwrap() {
        Message::RegisterTMResponse(value) => value.identified,
        Message::RegisterRMResponse(value) => value.identified,
        _ => panic!("wrong registration response"),
    };
    assert_eq!(actual, expected);
}
async fn socket(address: SocketAddr) -> TcpStream {
    TcpStream::connect(address).await.unwrap()
}
async fn count(pool: &sqlx::MySqlPool) -> i64 {
    sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_global_v1")
        .fetch_one(pool)
        .await
        .unwrap()
}

#[tokio::test]
#[ignore = "requires exclusively owned fresh MySQL and native TC sockets"]
async fn async_registration_keeps_authentication_identity_resources_and_oneway_boundaries() {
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
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    let policy = TcAccessPolicy::new(vec![
        TcCredential::new(
            "async-tm".into(),
            "async-group".into(),
            "async-tm-instance".into(),
            TcRole::Tm,
            TM_SECRET.into(),
            vec![],
        )
        .unwrap(),
        TcCredential::new(
            "async-rm".into(),
            "async-group".into(),
            "async-rm-instance".into(),
            TcRole::Rm,
            RM_SECRET.into(),
            vec![ResourceKey::new(BranchType::At, "mysql://orders".into()).unwrap()],
        )
        .unwrap(),
    ])
    .unwrap();
    let server = Arc::new(
        TcServer::new(
            TcServerConfig::new(address, peer::config(8), 16, 4, Duration::from_secs(2)).unwrap(),
            MySqlTransactionStore::new(pool.clone()),
            policy,
        )
        .unwrap(),
    );
    let (stop, stopped) = watch::channel(false);
    let serving = server.clone();
    let task = tokio::spawn(async move { serving.serve(listener, stopped).await });
    let mut blank_version = tm(TM_SECRET);
    if let Message::RegisterTMRequest(value) = &mut blank_version {
        value.version = " ".into();
    }
    for registration in [
        tm("incorrect-owned-async-secret"),
        rm("mysql://other"),
        blank_version,
    ] {
        let mut connection = socket(address).await;
        send(&mut connection, 1, registration, RequestType::RequestOneway).await;
        identified(&mut connection, 1, false).await;
        peer::eof(&mut connection).await;
        assert_eq!(count(&pool).await, 0);
        assert_eq!(server.registered_channels().unwrap(), 0);
    }
    // 同身份重复登记可回复，但不能把普通 oneway Begin 当成异步事务请求执行。
    let mut connection = socket(address).await;
    for id in [1, 2] {
        send(
            &mut connection,
            id,
            tm(TM_SECRET),
            RequestType::RequestOneway,
        )
        .await;
        identified(&mut connection, id, true).await;
    }
    send(
        &mut connection,
        3,
        peer::begin("forbidden-oneway"),
        RequestType::RequestOneway,
    )
    .await;
    peer::eof(&mut connection).await;
    assert_eq!(count(&pool).await, 0);
    // 正确 RM 仍不能调用 TM Begin，也不能用另一份有效凭据改绑为 TM。
    let mut connection = socket(address).await;
    send(
        &mut connection,
        1,
        rm("mysql://orders"),
        RequestType::RequestOneway,
    )
    .await;
    identified(&mut connection, 1, true).await;
    assert_eq!(server.registered_channels().unwrap(), 1);
    send(
        &mut connection,
        2,
        peer::begin("wrong-role"),
        RequestType::RequestSync,
    )
    .await;
    assert!(
        matches!(peer::read(&mut connection).await.body, Some(Message::GlobalBeginResponse(value)) if value.response.result_code == ResultCode::Failed)
    );
    assert_eq!(count(&pool).await, 0);
    send(
        &mut connection,
        3,
        tm(TM_SECRET),
        RequestType::RequestOneway,
    )
    .await;
    identified(&mut connection, 3, false).await;
    peer::eof(&mut connection).await;
    assert_eq!(server.registered_channels().unwrap(), 0);
    // 异步登记之后仍沿原同步事务路径执行；复用原编号不能重复产生副作用。
    let mut connection = socket(address).await;
    send(
        &mut connection,
        1,
        tm(TM_SECRET),
        RequestType::RequestOneway,
    )
    .await;
    identified(&mut connection, 1, true).await;
    send(
        &mut connection,
        2,
        peer::begin("allowed-sync"),
        RequestType::RequestSync,
    )
    .await;
    let xid = peer::xid(peer::read(&mut connection).await);
    assert!(!xid.is_empty());
    assert_eq!(count(&pool).await, 1);
    send(
        &mut connection,
        2,
        peer::begin("duplicate-sync"),
        RequestType::RequestSync,
    )
    .await;
    peer::eof(&mut connection).await;
    assert_eq!(count(&pool).await, 1);
    stop.send(true).unwrap();
    tokio::time::timeout(Duration::from_secs(5), task)
        .await
        .unwrap()
        .unwrap()
        .unwrap();
    pool.close().await;
    println!("TC_ASYNC_REGISTRATION_AUTH_AND_ONEWAY_BOUNDARIES_VERIFIED");
}
