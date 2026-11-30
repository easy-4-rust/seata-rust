//! 真实 MySQL 的只读 XA 部署检查，不以静态配置成功代替物理绑定。
#![cfg(feature = "xa")]
#![allow(clippy::unwrap_used)]
#[path = "support/xa_managed_fixture.rs"]
mod fixture;
use std::{sync::Arc, time::Duration};

async fn waiting_connection(
    admin: &mut sqlx::MySqlConnection,
    user: &str,
    database: &str,
    previous: Option<u64>,
) -> u64 {
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    loop {
        let rows:Vec<(u64,)> = sqlx::query_as("SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.metadata_locks m JOIN performance_schema.threads t ON t.THREAD_ID=m.OWNER_THREAD_ID WHERE t.PROCESSLIST_USER=? AND m.OBJECT_SCHEMA=? AND m.OBJECT_NAME='seata_rs_xa_branch_v1' AND m.LOCK_STATUS='PENDING'")
            .bind(user).bind(database).fetch_all(&mut *admin).await.unwrap();
        if let Some((id,)) = rows.into_iter().find(|(id,)| Some(*id) != previous) {
            return id;
        }
        assert!(
            tokio::time::Instant::now() < deadline,
            "new owned metadata waiter not observed"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

#[tokio::test]
#[ignore = "requires isolated owned MySQL and actual metadata-lock observation"]
async fn xa_binding_cancellation_retires_blocked_connections() {
    let (mut admin, original, _) = fixture::seed().await;
    let user = std::env::var("SEATA_XA_CANCEL_USER").unwrap();
    let database = std::env::var("SEATA_MYSQL_DATABASE").unwrap();
    assert!(
        user.len() <= 32
            && user
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_')
    );
    assert!(database
        .bytes()
        .all(|byte| byte.is_ascii_alphanumeric() || byte == b'_'));
    sqlx::raw_sql(&format!("CREATE USER '{user}'@'%' IDENTIFIED BY 'xa-cancel-fixture-only'; GRANT ALL ON `{database}`.* TO '{user}'@'%'; GRANT PROCESS ON *.* TO '{user}'@'%';")).execute(&mut admin).await.unwrap();
    let options =
        fixture::owned_mysql::options_for_user(None, user.clone(), "xa-cancel-fixture-only".into())
            .pool_limits(2, Duration::from_secs(2))
            .unwrap()
            .operation_timeout(Duration::from_secs(15))
            .unwrap();
    let source = seata_db_mysql::MySqlDataSource::connect(options)
        .await
        .unwrap();
    let adapter = Arc::new(seata_db_mysql::MySqlXaResourceManager::new(source.clone()).unwrap());
    let mut holder = fixture::owned_mysql::admin().await;
    sqlx::raw_sql("LOCK TABLES seata_rs_xa_branch_v1 WRITE")
        .execute(&mut holder)
        .await
        .unwrap();
    let mut previous = None;
    let mut connections = Vec::new();
    for _ in 0..2 {
        let adapter = adapter.clone();
        let task = tokio::spawn(async move { adapter.verify_binding().await });
        let id = waiting_connection(&mut admin, &user, &database, previous).await;
        connections.push(id);
        previous = Some(id);
        // 真正观察 MDL 等待后取消；下一次调用必须建立不同连接，不能复用仍有旧命令的会话。
        task.abort();
        assert!(task.await.unwrap_err().is_cancelled());
    }
    sqlx::raw_sql("UNLOCK TABLES")
        .execute(&mut holder)
        .await
        .unwrap();
    adapter.verify_binding().await.unwrap();
    source.close().await.unwrap();
    let deadline = tokio::time::Instant::now() + Duration::from_secs(5);
    loop {
        let active: i64 = sqlx::query_scalar(
            "SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER=?",
        )
        .bind(&user)
        .fetch_one(&mut admin)
        .await
        .unwrap();
        if active == 0 {
            break;
        }
        assert!(tokio::time::Instant::now() < deadline);
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
    assert_ne!(connections[0], connections[1]);
    fixture::record(
        "cancelled-xa-binding",
        serde_json::json!({"metadata_wait_observed":true,"cancelled_calls":2,"distinct_connections":connections,"post_cancel_binding_verified":true,"owned_sessions_after_close":0}),
    );
    original.close().await.unwrap();
}

#[tokio::test]
#[ignore = "requires isolated owned MySQL"]
async fn xa_binding_checks_all_five_tables_without_creating_rows() {
    let (mut admin, source, adapter) = fixture::seed().await;
    adapter.verify_binding().await.unwrap();
    let tables = [
        "seata_rs_xa_branch_v1",
        "seata_rs_xa_commit_witness_v1",
        "seata_rs_xa_prepare_evidence_v1",
        "seata_rs_xa_guard_enrollment_v1",
        "seata_rs_xa_session_guard_v1",
    ];
    for table in tables {
        sqlx::raw_sql(&format!(
            "ALTER TABLE {table} ADD COLUMN unexpected_binding_column INT NULL"
        ))
        .execute(&mut admin)
        .await
        .unwrap();
        assert!(
            adapter.verify_binding().await.is_err(),
            "extra column accepted in {table}"
        );
        sqlx::raw_sql(&format!(
            "ALTER TABLE {table} DROP COLUMN unexpected_binding_column"
        ))
        .execute(&mut admin)
        .await
        .unwrap();
        adapter.verify_binding().await.unwrap();
        sqlx::raw_sql(&format!("RENAME TABLE {table} TO {table}_hidden"))
            .execute(&mut admin)
            .await
            .unwrap();
        assert!(
            adapter.verify_binding().await.is_err(),
            "missing table accepted: {table}"
        );
        sqlx::raw_sql(&format!("RENAME TABLE {table}_hidden TO {table}"))
            .execute(&mut admin)
            .await
            .unwrap();
        adapter.verify_binding().await.unwrap();
        let rows: i64 = sqlx::query_scalar(&format!("SELECT COUNT(*) FROM {table}"))
            .fetch_one(&mut admin)
            .await
            .unwrap();
        assert_eq!(rows, 0);
    }
    for (variable, bad, good) in [
        ("xa_detach_on_prepare", "OFF", "ON"),
        ("innodb_flush_log_at_trx_commit", "0", "1"),
    ] {
        sqlx::raw_sql(&format!("SET GLOBAL {variable}={bad}"))
            .execute(&mut admin)
            .await
            .unwrap();
        let rejected = adapter.verify_binding().await.is_err();
        sqlx::raw_sql(&format!("SET GLOBAL {variable}={good}"))
            .execute(&mut admin)
            .await
            .unwrap();
        assert!(
            rejected,
            "invalid XA session/durability profile accepted: {variable}"
        );
        adapter.verify_binding().await.unwrap();
    }
    fixture::record(
        "readonly-xa-binding",
        serde_json::json!({"tables_checked":5,"extra_column_rejections":5,"missing_table_rejections":5,"session_profile_rejections":2,"data_rows":0}),
    );
    source.close().await.unwrap();
}
