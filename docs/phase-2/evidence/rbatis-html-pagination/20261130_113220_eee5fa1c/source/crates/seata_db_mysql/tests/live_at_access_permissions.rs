//! 真实只准备的权限采样、撤权、预算和取消；由独占回环原包夹具执行。
#![allow(clippy::unwrap_used, clippy::expect_used, dead_code)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
use seata_at::MySqlJdbcProfile;
use seata_db_mysql::{DbError, MySqlAtAccessPlan, MySqlDataSource};
use std::{path::PathBuf, time::Duration};
use tokio::time::{sleep, Instant};

#[tokio::test]
#[ignore = "requires owned MySQL and unmodified raw MySQL recorder; native_at_access_prepare.py"]
async fn access_probes_only_prepare_and_recheck_revoked_permissions() {
    let out = PathBuf::from(std::env::var("SEATA_ACCESS_OUT").unwrap());
    std::fs::create_dir_all(&out).unwrap();
    let admin_port = std::env::var("SEATA_ACCESS_ADMIN_PORT")
        .unwrap()
        .parse()
        .unwrap();
    let mut admin = owned_mysql::admin_at(admin_port).await;
    sqlx::raw_sql("CREATE TABLE access_items(id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=1000; INSERT INTO access_items VALUES(1,10); CREATE TABLE access_other(id INT PRIMARY KEY) ENGINE=InnoDB; INSERT INTO access_other VALUES(1)").execute(&mut admin).await.unwrap();
    let mut grants=String::from("GRANT SELECT,INSERT,DELETE ON admission.access_items TO 'access_probe'@'%'; GRANT UPDATE(v) ON admission.access_items TO 'access_probe'@'%'; GRANT SELECT,INSERT,DELETE ON admission.access_other TO 'access_probe'@'%';");
    let mut names = Vec::new();
    for n in 0..64 {
        let name = format!("access_bound_{n}");
        grants.push_str(&format!("CREATE TABLE `{name}`(id INT PRIMARY KEY) ENGINE=InnoDB; GRANT SELECT,INSERT,DELETE ON admission.`{name}` TO 'access_probe'@'%';"));
        names.push(name);
    }
    sqlx::raw_sql(&grants).execute(&mut admin).await.unwrap();
    sqlx::query("UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_statements_history_long'").execute(&mut admin).await.unwrap();
    let options = owned_mysql::options_for_user(
        None,
        "access_probe".into(),
        std::env::var("SEATA_MYSQL_PASSWORD").unwrap(),
    )
    .with_java_tc_mysql_db_lock_profile()
    .require_at_jdbc_profile_binding()
    .operation_timeout(Duration::from_secs(20))
    .unwrap();
    let source = MySqlDataSource::connect(options.clone()).await.unwrap();
    let plan = MySqlAtAccessPlan::new(vec!["access_items".into(), "access_other".into()]).unwrap();
    source
        .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
        .await
        .unwrap();
    source
        .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
        .await
        .unwrap();
    let mut rejected = Vec::new();
    for (label, privilege, table) in [
        ("undo_delete", "DELETE", "undo_log"),
        ("business_insert", "INSERT", "access_items"),
        ("business_update_column", "UPDATE(v)", "access_items"),
        ("second_table_select", "SELECT", "access_other"),
        (
            "terminal_update_column",
            "UPDATE(commit_terminal)",
            "seata_rs_at_branch_v1",
        ),
    ] {
        sqlx::raw_sql(&format!(
            "REVOKE {privilege} ON admission.{table} FROM 'access_probe'@'%'"
        ))
        .execute(&mut admin)
        .await
        .unwrap();
        let error = source
            .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
            .await
            .unwrap_err();
        assert!(
            matches!(
                &error,
                DbError::Driver {
                    code: Some(1142 | 1143),
                    ..
                }
            ),
            "{label}: {error:?}"
        );
        let events:Vec<String>=sqlx::query_scalar("SELECT CAST(JSON_ARRAY(EVENT_NAME,MYSQL_ERRNO,SQL_TEXT) AS CHAR) FROM performance_schema.events_statements_history_long WHERE MYSQL_ERRNO IN (1142,1143) ORDER BY THREAD_ID,EVENT_ID").fetch_all(&mut admin).await.unwrap();
        rejected.push(serde_json::json!({"label":label,"error":error.to_string(),"events":events}));
        sqlx::raw_sql(&format!(
            "GRANT {privilege} ON admission.{table} TO 'access_probe'@'%'"
        ))
        .execute(&mut admin)
        .await
        .unwrap();
        source
            .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
            .await
            .unwrap();
    }
    let bound = MySqlAtAccessPlan::new(names).unwrap();
    source
        .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &bound)
        .await
        .unwrap();
    let mut lock = owned_mysql::admin_at(admin_port).await;
    sqlx::raw_sql("LOCK TABLES access_items WRITE")
        .execute(&mut lock)
        .await
        .unwrap();
    let task_source = source.clone();
    let task_plan = plan.clone();
    let task = tokio::spawn(async move {
        task_source
            .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &task_plan)
            .await
    });
    let deadline = Instant::now() + Duration::from_secs(5);
    while pending(&mut admin).await == 0 {
        assert!(!task.is_finished());
        assert!(
            Instant::now() < deadline,
            "real metadata wait was not observed"
        );
        sleep(Duration::from_millis(10)).await;
    }
    task.abort();
    assert!(task.await.unwrap_err().is_cancelled());
    drained(&mut admin).await;
    sqlx::raw_sql("UNLOCK TABLES")
        .execute(&mut lock)
        .await
        .unwrap();
    source
        .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
        .await
        .unwrap();
    let short = MySqlDataSource::connect(
        options
            .operation_timeout(Duration::from_millis(300))
            .unwrap(),
    )
    .await
    .unwrap();
    sqlx::raw_sql("LOCK TABLES access_items WRITE")
        .execute(&mut lock)
        .await
        .unwrap();
    let started = Instant::now();
    assert!(matches!(
        short
            .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
            .await,
        Err(DbError::Deadline { .. })
    ));
    assert!(started.elapsed() < Duration::from_secs(3));
    drained(&mut admin).await;
    sqlx::raw_sql("UNLOCK TABLES")
        .execute(&mut lock)
        .await
        .unwrap();
    source
        .verify_at_rm_access(MySqlJdbcProfile::Connector8Default, &plan)
        .await
        .unwrap();
    let rows: Vec<(u64, i32)> = sqlx::query_as("SELECT id,v FROM access_items ORDER BY id")
        .fetch_all(&mut admin)
        .await
        .unwrap();
    assert_eq!(rows, vec![(1, 10)]);
    let sequence:u64=sqlx::query_scalar("SELECT AUTO_INCREMENT FROM information_schema.TABLES WHERE TABLE_SCHEMA='admission' AND TABLE_NAME='access_items'").fetch_one(&mut admin).await.unwrap();
    assert_eq!(sequence, 1000);
    let counts:(i64,i64,i64,i64,i64)=sqlx::query_as("SELECT (SELECT COUNT(*) FROM global_table),(SELECT COUNT(*) FROM branch_table),(SELECT COUNT(*) FROM undo_log),(SELECT COUNT(*) FROM seata_rs_at_branch_v1),(SELECT COUNT(*) FROM seata_rs_at_commit_attempt)").fetch_one(&mut admin).await.unwrap();
    assert_eq!(counts, (0, 0, 0, 0, 0));
    std::fs::write(out.join("access-probe.json"),serde_json::to_vec_pretty(&serde_json::json!({"revoked":rejected,"bound_tables":64,"cancelled_wait_drained":true,"deadline_wait_drained":true,"fresh_probe_succeeded":true,"rows":rows,"sequence":sequence,"control_counts":counts})).unwrap()).unwrap();
    short.close().await.unwrap();
    source.close().await.unwrap();
}

async fn pending(admin: &mut sqlx::MySqlConnection) -> i64 {
    sqlx::query_scalar("SELECT COUNT(*) FROM performance_schema.metadata_locks WHERE OBJECT_SCHEMA='admission' AND OBJECT_NAME='access_items' AND LOCK_STATUS='PENDING'").fetch_one(admin).await.unwrap()
}
async fn drained(admin: &mut sqlx::MySqlConnection) {
    let deadline = Instant::now() + Duration::from_secs(3);
    while pending(admin).await != 0 {
        assert!(
            Instant::now() < deadline,
            "cancelled access probe retained a metadata lease"
        );
        sleep(Duration::from_millis(10)).await;
    }
}
