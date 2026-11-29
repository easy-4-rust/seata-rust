//! 在原 INSERT 完成、发现键查询之前插入外部行，真实验证 RR 归属与补偿范围前置条件。
#![allow(clippy::unwrap_used, clippy::expect_used)]
#[path = "support/owned_mysql.rs"]
mod owned_mysql;
#[path = "support/query_barrier_proxy.rs"]
mod query_barrier_proxy;
use seata_at::SqlRecognizerFactory;
use seata_db_mysql::MySqlDataSource;
use std::{path::PathBuf, time::Duration};
use tokio::time::{sleep, Instant};

#[tokio::test]
#[ignore = "requires owned MySQL with increment 7/offset 3; native_auto_increment.py"]
async fn original_rr_snapshot_excludes_peer_generated_keys() {
    let out = PathBuf::from(std::env::var("SEATA_BATCH_SNAPSHOT_OUT").unwrap());
    std::fs::create_dir_all(&out).unwrap();
    let mut admin = owned_mysql::admin().await;
    for empty in [false, true] {
        sqlx::raw_sql("DROP TABLE IF EXISTS auto_items; CREATE TABLE auto_items(id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,v INT NOT NULL) ENGINE=InnoDB AUTO_INCREMENT=100")
            .execute(&mut admin).await.unwrap();
        if !empty {
            sqlx::query("INSERT INTO auto_items(id,v) VALUES(1,10)")
                .execute(&mut admin)
                .await
                .unwrap();
        }
        let prefix = b"\x16SELECT `id` FROM `auto_items` WHERE `id` >= ? ORDER BY `id` LIMIT 1025";
        let proxy = query_barrier_proxy::QueryBarrierProxy::start(
            std::env::var("SEATA_MYSQL_PORT").unwrap().parse().unwrap(),
            prefix.to_vec(),
        )
        .await;
        let source = MySqlDataSource::connect(
            owned_mysql::options(Some(proxy.port))
                .operation_timeout(Duration::from_secs(15))
                .unwrap(),
        )
        .await
        .unwrap();
        let mut local = source.begin().await.unwrap();
        let sql =
            SqlRecognizerFactory::recognize("INSERT INTO auto_items(v) VALUES(20),(30)").unwrap();
        let execute = local.execute_with_result(&sql, &[]);
        let peer = async {
            let deadline = Instant::now() + Duration::from_secs(10);
            while !proxy.captured() {
                assert!(Instant::now() < deadline, "actual key query not captured");
                sleep(Duration::from_millis(10)).await;
            }
            let packet = proxy.captured_packet().unwrap();
            assert!(packet[4..].starts_with(prefix));
            let own_invisible: i64 =
                sqlx::query_scalar("SELECT COUNT(*) FROM auto_items WHERE v IN (20,30)")
                    .fetch_one(&mut admin)
                    .await
                    .unwrap();
            assert_eq!(own_invisible, 0);
            let result = sqlx::query("INSERT INTO auto_items(v) VALUES(999)")
                .execute(&mut admin)
                .await
                .unwrap();
            assert_eq!(result.last_insert_id(), 115);
            proxy.release();
            packet
        };
        let (result, packet) = tokio::join!(execute, peer);
        let receipt = result.unwrap();
        assert_eq!(receipt.rows_affected(), 2);
        assert_eq!(receipt.last_insert_id(), 101);
        local.rollback().await.unwrap();
        let after: Vec<(u64, i32)> = sqlx::query_as("SELECT id,v FROM auto_items ORDER BY id")
            .fetch_all(&mut admin)
            .await
            .unwrap();
        assert_eq!(
            after,
            if empty {
                vec![(115, 999)]
            } else {
                vec![(1, 10), (115, 999)]
            }
        );
        std::fs::write(out.join(if empty {"empty.json"}else{"populated.json"}),serde_json::to_vec_pretty(&serde_json::json!({
            "empty":empty,"first_id":receipt.last_insert_id(),"affected":receipt.rows_affected(),"after_rollback":after,"captured_packet":packet,
            "uncommitted_own_rows_visible":false,"peer_id":115})).unwrap()).unwrap();
        source.close().await.unwrap();
        proxy.shutdown().await;
    }
}
