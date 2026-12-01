//! 原生合并帧的整批准入与逐子授权，使用真实独占 MySQL。
#![allow(clippy::unwrap_used)]
#[allow(dead_code)]
#[path = "../../../crates/seata_transport/tests/support/session_peer.rs"]
mod peer;
use seata_protocol::protocol::{MergedWarpMessage, RegisterTMRequest, RpcMessage};
use seata_protocol::transaction::BranchRegisterRequest;
use seata_protocol::{BranchType, Message, RequestType, ResultCode};
use seata_server::{
    MySqlTransactionStore, TcAccessPolicy, TcCredential, TcRole, TcServer, TcServerConfig,
};
use sqlx::mysql::{MySqlConnectOptions, MySqlPoolOptions, MySqlSslMode};
use std::{net::SocketAddr, sync::Arc, time::Duration};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::watch,
};

fn registration() -> Message {
    Message::RegisterTMRequest(RegisterTMRequest {
        version: "2.5.0".into(),
        application_id: "batch-tm".into(),
        transaction_service_group: "batch-group".into(),
        extra_data: "owned-batch-tm-secret".into(),
    })
}
fn merged(parent: i32, children: Vec<Message>, ids: Vec<i32>) -> RpcMessage {
    let mut frame = peer::reply(
        parent,
        Message::MergedWarpMessage(MergedWarpMessage {
            msgs: children,
            msg_ids: ids,
        }),
    );
    frame.message_type = RequestType::RequestOneway;
    frame
}
async fn connect(address: SocketAddr) -> TcpStream {
    let mut socket = TcpStream::connect(address).await.unwrap();
    let mut request = peer::reply(1, registration());
    request.message_type = RequestType::RequestSync;
    peer::write(&mut socket, request).await;
    assert!(
        matches!(peer::read(&mut socket).await.body, Some(Message::RegisterTMResponse(reply)) if reply.identified)
    );
    socket
}
async fn count(pool: &sqlx::MySqlPool) -> i64 {
    sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_global_v1")
        .fetch_one(pool)
        .await
        .unwrap()
}

#[tokio::test]
#[ignore = "requires exclusively owned fresh MySQL and actual native TC sockets"]
async fn merged_admission_rejects_without_partial_effects_and_checks_each_child_role() {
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
    let policy = TcAccessPolicy::new(vec![TcCredential::new(
        "batch-tm".into(),
        "batch-group".into(),
        "batch-instance".into(),
        TcRole::Tm,
        "owned-batch-tm-secret".into(),
        vec![],
    )
    .unwrap()])
    .unwrap();
    let server = Arc::new(
        TcServer::new(
            TcServerConfig::new(address, peer::config(16), 16, 10, Duration::from_secs(2)).unwrap(),
            MySqlTransactionStore::new(pool.clone()),
            policy,
        )
        .unwrap(),
    );
    let (stop, stopped) = watch::channel(false);
    let task = tokio::spawn(async move { server.serve(listener, stopped).await });
    let malformed = vec![
        merged(70, vec![], vec![]),
        merged(70, vec![peer::begin("a"), peer::begin("b")], vec![8, 8]),
        merged(70, vec![peer::begin("parent collision")], vec![70]),
        merged(70, vec![peer::begin("registration reuse")], vec![1]),
        merged(70, vec![peer::begin("missing IDs")], vec![]),
        merged(
            70,
            vec![Message::MergedWarpMessage(MergedWarpMessage {
                msgs: vec![peer::begin("nested")],
                msg_ids: vec![9],
            })],
            vec![8],
        ),
        merged(
            70,
            vec![peer::begin("must not execute"), registration()],
            vec![8, 9],
        ),
        merged(
            70,
            (0..9).map(|_| peer::begin("over budget")).collect(),
            (10..19).collect(),
        ),
    ];
    for frame in malformed {
        let mut socket = connect(address).await;
        peer::write(&mut socket, frame).await;
        peer::eof(&mut socket).await;
        assert_eq!(count(&pool).await, 0);
    }
    let mut socket = connect(address).await;
    let denied = Message::BranchRegisterRequest(BranchRegisterRequest {
        xid: Some("missing".into()),
        branch_type: BranchType::At,
        resource_id: Some("mysql://forbidden".into()),
        lock_key: Some("orders:1".into()),
        application_data: None,
    });
    peer::write(
        &mut socket,
        merged(
            70,
            vec![peer::begin("allowed first child"), denied],
            vec![-1, 0],
        ),
    )
    .await;
    let reply = peer::read(&mut socket).await;
    assert_eq!(reply.id, 70);
    let Some(Message::MergeResultMessage(results)) = reply.body else {
        panic!("missing merge result")
    };
    let results = results.msgs.unwrap();
    assert!(
        matches!(&results[0], Message::GlobalBeginResponse(value) if value.response.result_code == ResultCode::Success)
    );
    assert!(
        matches!(&results[1], Message::BranchRegisterResponse(value) if value.response.result_code == ResultCode::Failed)
    );
    assert_eq!(count(&pool).await, 1);
    // 第二批一个编号重用即拒绝整批，新编号子请求也不能先执行。
    peer::write(
        &mut socket,
        merged(
            80,
            vec![peer::begin("fresh child"), peer::begin("reused child")],
            vec![9, -1],
        ),
    )
    .await;
    peer::eof(&mut socket).await;
    assert_eq!(count(&pool).await, 1);
    let branches: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM seata_rs_tc_branch_v1")
        .fetch_one(&pool)
        .await
        .unwrap();
    assert_eq!(branches, 0);
    stop.send(true).unwrap();
    task.await.unwrap().unwrap();
    pool.close().await;
}
