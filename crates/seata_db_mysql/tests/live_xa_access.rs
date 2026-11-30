//! 原绑定不能替代二阶段控制写权限：用真实撤权验证显式访问采样。
#![cfg(feature = "xa")]
#![allow(clippy::unwrap_used)]
#[path = "support/xa_managed_fixture.rs"]
mod fixture;

#[tokio::test]
#[ignore = "requires owned TLS MySQL and separate XA role templates"]
async fn revoked_phase_update_is_rejected_without_writing_rows() {
    let (mut admin, writer, _) = fixture::seed().await;
    let source = seata_db_mysql::MySqlDataSource::connect(fixture::owned_mysql::options_for_user(
        None,
        "host_tls_two".into(),
        std::env::var("SEATA_MYSQL_PASSWORD").unwrap(),
    ))
    .await
    .unwrap();
    let manager = seata_db_mysql::MySqlXaResourceManager::new(source.clone()).unwrap();
    manager
        .verify_rm_access(std::time::Duration::from_secs(5))
        .await
        .unwrap();
    let changes = [
        ("branch_insert", "INSERT", "admission.seata_rs_xa_branch_v1"),
        (
            "branch_phase",
            "UPDATE(phase)",
            "admission.seata_rs_xa_branch_v1",
        ),
        (
            "branch_completed",
            "UPDATE(completed)",
            "admission.seata_rs_xa_branch_v1",
        ),
        (
            "guard_insert",
            "INSERT",
            "admission.seata_rs_xa_session_guard_v1",
        ),
        (
            "prepare_phase",
            "UPDATE(phase)",
            "admission.seata_rs_xa_prepare_evidence_v1",
        ),
        ("branch_select", "SELECT", "admission.seata_rs_xa_branch_v1"),
        (
            "witness_select",
            "SELECT",
            "admission.seata_rs_xa_commit_witness_v1",
        ),
        (
            "prepare_select",
            "SELECT",
            "admission.seata_rs_xa_prepare_evidence_v1",
        ),
        (
            "enrollment_select",
            "SELECT",
            "admission.seata_rs_xa_guard_enrollment_v1",
        ),
        (
            "guard_select",
            "SELECT",
            "admission.seata_rs_xa_session_guard_v1",
        ),
        ("schema_lock", "LOCK TABLES", "admission.*"),
        (
            "metadata_execute",
            "EXECUTE",
            "PROCEDURE admission.seata_rs_at_constraint_flags_v1",
        ),
        ("recover_admin", "XA_RECOVER_ADMIN", "*.*"),
    ];
    let mut cases = Vec::new();
    for (name, privilege, scope) in changes {
        sqlx::raw_sql(&format!(
            "REVOKE {privilege} ON {scope} FROM 'host_tls_two'@'%'"
        ))
        .execute(&mut admin)
        .await
        .unwrap();
        let binding_passed = manager.verify_binding().await.is_ok();
        let result = manager
            .verify_rm_access(std::time::Duration::from_secs(5))
            .await;
        sqlx::raw_sql(&format!(
            "GRANT {privilege} ON {scope} TO 'host_tls_two'@'%'"
        ))
        .execute(&mut admin)
        .await
        .unwrap();
        assert!(result.is_err(), "missing {name} passed the access check");
        manager
            .verify_rm_access(std::time::Duration::from_secs(5))
            .await
            .unwrap();
        cases.push(serde_json::json!({"permission":name,"binding_passed":binding_passed,"access_rejected":true,"restored":true}));
    }
    for duration in [
        std::time::Duration::ZERO,
        std::time::Duration::from_secs(31),
    ] {
        assert!(matches!(
            manager.verify_rm_access(duration).await,
            Err(seata_db_mysql::DbError::Invalid {
                reason: "XA access duration budget"
            })
        ));
    }
    let rows: i64 = sqlx::query_scalar("SELECT (SELECT COUNT(*) FROM xa_managed)+(SELECT COUNT(*) FROM seata_rs_xa_branch_v1)+(SELECT COUNT(*) FROM seata_rs_xa_commit_witness_v1)+(SELECT COUNT(*) FROM seata_rs_xa_prepare_evidence_v1)+(SELECT COUNT(*) FROM seata_rs_xa_guard_enrollment_v1)+(SELECT COUNT(*) FROM seata_rs_xa_session_guard_v1)")
        .fetch_one(&mut admin).await.unwrap();
    assert_eq!(rows, 0);
    fixture::record(
        "xa-rm-access",
        serde_json::json!({"cases":cases,"data_rows":rows,"invalid_budgets_rejected":2}),
    );
    source.close().await.unwrap();
    writer.close().await.unwrap();
}

#[tokio::test]
#[ignore = "requires actual owned metadata waiters and independent root observer"]
async fn cancellation_and_deadline_retire_access_probe_connections() {
    let (mut admin, writer, _) = fixture::seed().await;
    let source = seata_db_mysql::MySqlDataSource::connect(fixture::owned_mysql::options_for_user(
        None,
        "host_tls_two".into(),
        std::env::var("SEATA_MYSQL_PASSWORD").unwrap(),
    ))
    .await
    .unwrap();
    let manager =
        std::sync::Arc::new(seata_db_mysql::MySqlXaResourceManager::new(source.clone()).unwrap());
    let mut holder = fixture::owned_mysql::admin().await;
    let mut seen = Vec::new();
    for cancel in [true, false] {
        sqlx::raw_sql("LOCK TABLES seata_rs_xa_branch_v1 WRITE")
            .execute(&mut holder)
            .await
            .unwrap();
        let actor = manager.clone();
        let task = tokio::spawn(async move {
            actor
                .verify_rm_access(std::time::Duration::from_secs(if cancel { 15 } else { 2 }))
                .await
        });
        let stop = tokio::time::Instant::now() + std::time::Duration::from_secs(5);
        let id = loop {
            let rows: Vec<(u64,)> = sqlx::query_as("SELECT DISTINCT t.PROCESSLIST_ID FROM performance_schema.metadata_locks m JOIN performance_schema.threads t ON t.THREAD_ID=m.OWNER_THREAD_ID WHERE t.PROCESSLIST_USER='host_tls_two' AND m.OBJECT_SCHEMA='admission' AND m.OBJECT_NAME='seata_rs_xa_branch_v1' AND m.LOCK_STATUS='PENDING'")
                .fetch_all(&mut admin).await.unwrap();
            if let Some((id,)) = rows.into_iter().find(|(id,)| !seen.contains(id)) {
                break id;
            }
            assert!(
                tokio::time::Instant::now() < stop,
                "access waiter not observed"
            );
            tokio::time::sleep(std::time::Duration::from_millis(20)).await;
        };
        seen.push(id);
        if cancel {
            task.abort();
            assert!(task.await.unwrap_err().is_cancelled());
        } else {
            assert!(matches!(
                task.await.unwrap(),
                Err(seata_db_mysql::DbError::Deadline {
                    operation: "XA RM access"
                })
            ));
        }
        sqlx::raw_sql("UNLOCK TABLES")
            .execute(&mut holder)
            .await
            .unwrap();
        manager
            .verify_rm_access(std::time::Duration::from_secs(5))
            .await
            .unwrap();
    }
    source.close().await.unwrap();
    writer.close().await.unwrap();
    let stop = tokio::time::Instant::now() + std::time::Duration::from_secs(5);
    loop {
        let count: i64 = sqlx::query_scalar(
            "SELECT COUNT(*) FROM performance_schema.threads WHERE PROCESSLIST_USER='host_tls_two'",
        )
        .fetch_one(&mut admin)
        .await
        .unwrap();
        if count == 0 {
            break;
        }
        assert!(
            tokio::time::Instant::now() < stop,
            "access connections did not retire"
        );
        tokio::time::sleep(std::time::Duration::from_millis(20)).await;
    }
    fixture::record(
        "xa-access-retirement",
        serde_json::json!({"cancelled_connection":seen[0],"timed_out_connection":seen[1],"distinct_connections":seen[0]!=seen[1],"post_failure_check_passed":true,"active_host_sessions":0}),
    );
}
