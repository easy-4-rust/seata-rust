//! 原 QUIT、对端 EOF、取消、协议错误和真实 TLS；对应 Java Connection 关闭职责的 Rust 时序验证。
#![allow(clippy::unwrap_used, clippy::expect_used)]
#[path = "support/mysql_quit_proxy.rs"]
mod mysql_quit_proxy;
#[path = "support/owned_mysql.rs"]
#[allow(dead_code)] // 公共夹具还提供本目标不使用的业务数据源选项。
mod owned_mysql;
use mysql_quit_proxy::MySqlQuitProxy;
use sqlx::{mysql::MySqlConnectOptions, Connection, MySqlConnection};
use std::{path::PathBuf, time::Duration};

#[tokio::test]
#[ignore = "需要控制器提供独占 MySQL、原 TCP 四元组及输出目录"]
async fn metadata_close_waits_for_original_server_eof() {
    tokio::time::timeout(Duration::from_secs(60), run())
        .await
        .unwrap();
}

async fn run() {
    let out = PathBuf::from(std::env::var("SEATA_PEER_CLOSE_OUT").unwrap());
    assert!(owned_mysql::is_owned_runtime_path(&out));
    let mode = std::env::var("SEATA_PEER_CLOSE_CASE").unwrap_or_else(|_| "pass".into());
    assert!([
        "pass",
        "extra",
        "deadline",
        "tls",
        "active",
        "default",
        "pool",
        "pool-active"
    ]
    .contains(&mode.as_str()));
    let port = std::env::var("SEATA_MYSQL_PORT").unwrap().parse().unwrap();
    let proxy = if matches!(
        mode.as_str(),
        "pass" | "extra" | "deadline" | "default" | "pool" | "pool-active"
    ) {
        Some(MySqlQuitProxy::start(port, vec![1], mode == "extra").await)
    } else {
        None
    };
    let target = proxy.as_ref().map_or(port, |proxy| proxy.port);
    let options = MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(target)
        .username("root")
        .password(&std::env::var("SEATA_MYSQL_PASSWORD").unwrap())
        .database(&std::env::var("SEATA_MYSQL_DATABASE").unwrap())
        .ssl_mode(if mode == "tls" {
            sqlx::mysql::MySqlSslMode::Required
        } else {
            sqlx::mysql::MySqlSslMode::Disabled
        });
    let mut connection = MySqlConnection::connect_with(&options).await.unwrap();
    let id: u64 = sqlx::query_scalar("SELECT CONNECTION_ID()")
        .fetch_one(&mut connection)
        .await
        .unwrap();
    let cipher = if mode == "tls" {
        let (_, cipher): (String, String) = sqlx::query_as("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
            .fetch_one(&mut connection)
            .await
            .unwrap();
        assert!(!cipher.is_empty());
        Some(cipher)
    } else {
        None
    };
    std::fs::write(out.join("connected.json"), serde_json::to_vec(&serde_json::json!({
        "pid":std::process::id(),"proxy_port":target,"server_connection_id":id,"mode":mode,"tls_cipher":cipher})).unwrap()).unwrap();
    while !out.join("allow-close").exists() {
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    let mut admin = owned_mysql::admin().await;
    let alive: i64 = sqlx::query_scalar(
        "SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID=?",
    )
    .bind(id)
    .fetch_one(&mut admin)
    .await
    .unwrap();
    assert_eq!(alive, 1);
    if proxy.is_none() {
        std::fs::write(
            out.join("held.json"),
            serde_json::to_vec(&serde_json::json!({
            "mode":mode,"barrier":false,"completed_before_release":null,
            "server_session_alive":alive,"quit_hex":null,"server_connection_id":id}))
            .unwrap(),
        )
        .unwrap();
    }
    let mut completed_before_release = None;
    let outcome;
    if let Some(proxy) = &proxy {
        let fast = mode == "default" || mode == "pool-active";
        let use_trait = fast || mode == "pool";
        if mode == "pool" || mode == "pool-active" {
            connection.enable_peer_eof_close();
        }
        if mode == "pool" || mode == "default" {
            connection.ping().await.unwrap();
        }
        if mode == "pool-active" {
            sqlx::query("CREATE TABLE peer_close_business(id INT PRIMARY KEY)")
                .execute(&mut connection)
                .await
                .unwrap();
            sqlx::raw_sql("START TRANSACTION")
                .execute(&mut connection)
                .await
                .unwrap();
            sqlx::query("INSERT INTO peer_close_business VALUES(1)")
                .execute(&mut connection)
                .await
                .unwrap();
        }
        let mut closing = tokio::spawn(async move {
            if use_trait {
                connection.close().await
            } else {
                connection.close_with_peer_eof().await
            }
        });
        while !proxy.captured() {
            assert!(
                fast || !closing.is_finished(),
                "close ended without sending the original QUIT"
            );
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
        assert_eq!(proxy.captured_packet().unwrap(), [1, 0, 0, 0, 1]);
        let held_alive: i64 = sqlx::query_scalar(
            "SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID=?",
        )
        .bind(id)
        .fetch_one(&mut admin)
        .await
        .unwrap();
        assert_eq!(
            held_alive, 1,
            "original session must be live while QUIT is held"
        );
        // 取消等待保留同一任务；期限场景随后明确取消该任务，不声称关闭成功。
        let early = tokio::time::timeout(Duration::from_millis(150), &mut closing).await;
        completed_before_release = Some(early.is_ok());
        std::fs::write(
            out.join("held.json"),
            serde_json::to_vec(&serde_json::json!({
            "mode":mode,"barrier":true,"completed_before_release":completed_before_release,
            "server_session_alive":held_alive,"quit_hex":"0100000001","server_connection_id":id}))
            .unwrap(),
        )
        .unwrap();
        if mode == "deadline" {
            assert!(early.is_err());
            closing.abort();
            assert!(closing.await.unwrap_err().is_cancelled());
            outcome = "cancelled";
            proxy.release();
        } else {
            proxy.release();
            let result = match early {
                Ok(result) => result.unwrap(),
                Err(_) => closing.await.unwrap(),
            };
            if mode == "extra" {
                assert!(
                    matches!(result, Err(sqlx::Error::Protocol(ref message)) if message == "unexpected data after COM_QUIT")
                );
                outcome = "unexpected_data_rejected";
            } else {
                result.unwrap();
                outcome = if mode == "default" {
                    "closed_default"
                } else if mode == "pool" {
                    "closed_pool"
                } else if mode == "pool-active" {
                    "active_fast_closed_and_rolled_back"
                } else {
                    "closed"
                };
            }
        }
    } else if mode == "active" {
        sqlx::query("CREATE TABLE peer_close_business(id INT PRIMARY KEY)")
            .execute(&mut connection)
            .await
            .unwrap();
        sqlx::raw_sql("START TRANSACTION")
            .execute(&mut connection)
            .await
            .unwrap();
        sqlx::query("INSERT INTO peer_close_business VALUES(1)")
            .execute(&mut connection)
            .await
            .unwrap();
        assert!(
            matches!(connection.close_with_peer_eof().await, Err(sqlx::Error::Protocol(ref message)) if message == "peer EOF close requires an idle connection")
        );
        let rows: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM peer_close_business")
            .fetch_one(&mut admin)
            .await
            .unwrap();
        assert_eq!(rows, 0);
        outcome = "active_transaction_rejected_and_rolled_back";
    } else {
        connection.enable_peer_eof_close();
        connection.ping().await.unwrap();
        connection.close().await.unwrap();
        outcome = "closed_tls";
    }
    if let Some(proxy) = proxy {
        proxy.shutdown().await;
    }
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    loop {
        let remaining: i64 = sqlx::query_scalar(
            "SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_ID=?",
        )
        .bind(id)
        .fetch_one(&mut admin)
        .await
        .unwrap();
        if remaining == 0 {
            break;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "original MySQL session was not closed"
        );
        tokio::time::sleep(Duration::from_millis(10)).await;
    }
    if mode == "active" || mode == "pool-active" {
        let rows: i64 = sqlx::query_scalar("SELECT COUNT(*) FROM peer_close_business")
            .fetch_one(&mut admin)
            .await
            .unwrap();
        assert_eq!(rows, 0);
        std::fs::write(out.join("business.json"), b"{\"rows\":0}").unwrap();
    }
    admin.close().await.unwrap();
    std::fs::write(
        out.join("closed.json"),
        serde_json::to_vec(&serde_json::json!({"server_session_remaining":0,"outcome":outcome}))
            .unwrap(),
    )
    .unwrap();
    assert!(
        completed_before_release.is_none_or(|completed| completed == matches!(mode.as_str(), "default" | "pool-active")),
        "close completed before original server EOF"
    );
}
