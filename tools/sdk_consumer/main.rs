//! 独立消费者：默认运行上下文；MySQL 探针仅在显式提供测试环境时连接。
use seata_db_mysql::{MySqlDataSource, MySqlOptions};
use seata_orm_rbatis::{RbatisMySqlExecutor, RbatisMySqlPageExecutor};
use seata_tm::{GlobalTransactionRole, HttpXidPropagation, RootContext};
use std::error::Error;

fn original_executor<T: rbatis::executor::Executor>() -> &'static str {
    std::any::type_name::<T>()
}
#[cfg(feature = "borrowed_connection")]
fn original_connection<T: sea_orm::ConnectionTrait>() -> &'static str {
    std::any::type_name::<T>()
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    assert!(original_executor::<RbatisMySqlExecutor>().contains("RbatisMySqlExecutor"));
    assert!(original_executor::<RbatisMySqlPageExecutor>().contains("RbatisMySqlPageExecutor"));
    println!("SDK_CONSUMER_RBATIS_PAGE_TYPE_OK");
    #[cfg(feature = "borrowed_connection")]
    assert!(
        original_connection::<seata_orm_seaorm::SeaOrmMySqlConnection<'_>>()
            .contains("SeaOrmMySqlConnection")
    );
    let _ = std::mem::size_of::<seata_client::SeataClient>();
    HttpXidPropagation::scope(
        [("TX_XID", b"consumer:9007199254740993".as_slice())],
        || async {
            let context = RootContext::current().expect("incoming participant");
            assert_eq!(context.xid().as_str(), "consumer:9007199254740993");
            assert_eq!(context.role(), GlobalTransactionRole::Participant);
            tokio::task::yield_now().await;
            let mut headers = Vec::new();
            HttpXidPropagation::inject(&mut headers).expect("outgoing identity");
            assert_eq!(
                headers,
                vec![("TX_XID".to_owned(), b"consumer:9007199254740993".to_vec())]
            );
            #[cfg(feature = "axum")]
            {
                let mut typed = Default::default();
                assert!(seata_axum::HttpXidHeaders::inject(&mut typed).is_ok());
                let participant = seata_axum::HttpXidHeaders::extract(&typed).ok().flatten();
                assert_eq!(
                    participant.map(|v| (v.xid().as_str().to_owned(), v.role())),
                    Some((
                        "consumer:9007199254740993".to_owned(),
                        GlobalTransactionRole::Participant
                    ))
                );
                println!("SDK_CONSUMER_AXUM_HEADERS_OK");
            }
        },
    )
    .await?;
    assert!(RootContext::current().is_none());
    if let Ok(port) = std::env::var("SEATA_CONSUMER_MYSQL_PORT") {
        let options = MySqlOptions::new(
            "127.0.0.1".into(),
            port.parse()?,
            std::env::var("SEATA_CONSUMER_MYSQL_USER")?,
            std::env::var("SEATA_CONSUMER_MYSQL_PASSWORD")?,
            std::env::var("SEATA_CONSUMER_MYSQL_DATABASE")?,
        )?
        .with_insecure_loopback_tls()?;
        let source = MySqlDataSource::connect(options).await?;
        assert!(!source.server_version().is_empty());
        println!("SDK_CONSUMER_MYSQL_CONNECTED {}", source.server_version());
        source.close().await?;
    }
    println!("SDK_CONSUMER_CONTEXT_AND_ORM_OK");
    Ok(())
}
