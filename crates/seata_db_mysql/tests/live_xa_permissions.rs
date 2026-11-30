//! 分离 XA 账号的真实业务、隐藏约束及固定元数据过程授权边界。
#![cfg(feature = "xa")]
#![allow(clippy::unwrap_used)]
#[path = "support/xa_managed_fixture.rs"]
mod fixture;
use seata_at::SqlRecognizerFactory;
use seata_datasource::FieldValue;
use seata_db_mysql::{
    DbError, MySqlDataSource, MySqlXaDataSource, MySqlXaError, MySqlXaResourceManager,
};
use seata_xa::XaBranchXid;

async fn binding_rejected(managers: &[MySqlXaResourceManager], feature: &str) {
    for manager in managers {
        assert!(
            matches!(manager.verify_binding().await, Err(DbError::Unsupported { feature: actual }) if actual==feature)
        );
    }
}

async fn business_rejected(source: &MySqlDataSource, suffix: &str) {
    let mut transaction = MySqlXaDataSource::new(source.clone())
        .start(XaBranchXid::new(
            Some(format!("owned-privilege-{suffix}")),
            1,
        ))
        .await
        .unwrap();
    let result = transaction
        .execute(
            &SqlRecognizerFactory::recognize("INSERT INTO xa_managed(id,v) VALUES(?,?)").unwrap(),
            &[FieldValue::Signed(99), FieldValue::Signed(1)],
        )
        .await;
    assert!(matches!(
        result,
        Err(MySqlXaError::NotSent {
            source: DbError::Unsupported {
                feature: "XA trigger or foreign key"
            },
            ..
        })
    ));
    drop(transaction);
}

#[tokio::test]
#[ignore = "requires owned TLS MySQL, applied separate XA grants and locked definer"]
async fn restricted_roles_preserve_crud_and_reject_hidden_constraints() {
    let (mut admin, writer, _) = fixture::seed().await;
    assert_eq!(
        std::env::var("SEATA_XA_WRITER_USER").unwrap(),
        "xa_tls_writer"
    );
    let mut sources = vec![writer.clone()];
    for user in ["host_tls_one", "host_tls_two"] {
        sources.push(
            MySqlDataSource::connect(fixture::owned_mysql::options_for_user(
                None,
                user.into(),
                std::env::var("SEATA_MYSQL_PASSWORD").unwrap(),
            ))
            .await
            .unwrap(),
        );
    }
    let managers: Vec<_> = sources
        .iter()
        .map(|source| MySqlXaResourceManager::new(source.clone()).unwrap())
        .collect();
    for manager in &managers {
        manager.verify_binding().await.unwrap();
    }
    let mut transaction = MySqlXaDataSource::new(writer.clone())
        .start(XaBranchXid::new(Some("owned-privilege-crud".into()), 1))
        .await
        .unwrap();
    for (sql, values) in [
        (
            "INSERT INTO xa_managed(id,v) VALUES(?,?)",
            vec![FieldValue::Signed(99), FieldValue::Signed(1)],
        ),
        (
            "UPDATE xa_managed SET v=? WHERE id=?",
            vec![FieldValue::Signed(2), FieldValue::Signed(99)],
        ),
        (
            "DELETE FROM xa_managed WHERE id=?",
            vec![FieldValue::Signed(99)],
        ),
    ] {
        assert_eq!(
            transaction
                .execute(&SqlRecognizerFactory::recognize(sql).unwrap(), &values)
                .await
                .unwrap(),
            1
        );
    }
    transaction.rollback().await.unwrap();
    sqlx::raw_sql("CREATE TRIGGER xa_protocol_hidden BEFORE INSERT ON seata_rs_xa_branch_v1 FOR EACH ROW SET NEW.phase=NEW.phase")
        .execute(&mut admin).await.unwrap();
    binding_rejected(&managers, "table trigger").await;
    sqlx::raw_sql("DROP TRIGGER xa_protocol_hidden; CREATE DATABASE IF NOT EXISTS xa_priv_hidden; CREATE TABLE xa_priv_hidden.protocol_child(xid VARBINARY(64),branch_id BIGINT,FOREIGN KEY(xid,branch_id) REFERENCES admission.seata_rs_xa_branch_v1(xid,branch_id)) ENGINE=InnoDB")
        .execute(&mut admin).await.unwrap();
    binding_rejected(&managers, "inbound/outbound foreign key").await;
    sqlx::raw_sql("DROP TABLE xa_priv_hidden.protocol_child; CREATE TRIGGER xa_business_hidden BEFORE INSERT ON xa_managed FOR EACH ROW SET NEW.v=NEW.v")
        .execute(&mut admin).await.unwrap();
    business_rejected(&writer, "trigger").await;
    sqlx::raw_sql("DROP TRIGGER xa_business_hidden; CREATE TABLE xa_priv_hidden.business_child(id INT,FOREIGN KEY(id) REFERENCES admission.xa_managed(id)) ENGINE=InnoDB")
        .execute(&mut admin).await.unwrap();
    business_rejected(&writer, "foreign").await;
    sqlx::raw_sql("DROP TABLE xa_priv_hidden.business_child; REVOKE EXECUTE ON PROCEDURE admission.seata_rs_at_constraint_flags_v1 FROM 'host_tls_two'@'%'")
        .execute(&mut admin).await.unwrap();
    binding_rejected(&managers[2..], "metadata trigger visibility").await;
    sqlx::raw_sql("GRANT EXECUTE ON PROCEDURE admission.seata_rs_at_constraint_flags_v1 TO 'host_tls_two'@'%'")
        .execute(&mut admin).await.unwrap();
    for manager in &managers {
        manager.verify_binding().await.unwrap();
    }
    assert!(fixture::business(&mut admin).await.is_empty());
    fixture::record(
        "restricted-xa-roles",
        serde_json::json!({"roles":3,"crud_operations":3,"hidden_protocol_rejections":6,"hidden_business_rejections":2,"routine_revoke_rejections":1,"business_rows":0}),
    );
    for source in sources {
        source.close().await.unwrap();
    }
}
