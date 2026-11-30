//! 自有容器测试的连接配置；缺少运行器环境必须失败。
use seata_db_mysql::MySqlOptions;
use sqlx::Connection;

/// 参数为夹具路径；仅接受 Windows D 盘或运行器绑定 D 盘的 Linux 专用绝对目录。
#[allow(dead_code)] // 多个独立测试目标共用配置，只有文件夹具使用路径检查。
pub fn is_owned_runtime_path(path: &std::path::Path) -> bool {
    path.is_absolute()
        && if cfg!(windows) {
            path.to_string_lossy().starts_with("D:")
        } else {
            path.starts_with("/seata-owned-runtime")
        }
}

pub fn options(port: Option<u16>) -> MySqlOptions {
    options_for_user(
        port,
        "root".into(),
        std::env::var("SEATA_MYSQL_PASSWORD").unwrap(),
    )
}

/// 参数为自有库端口和夹具用户凭据；返回保持原资源身份的连接配置。
pub fn options_for_user(port: Option<u16>, user: String, password: String) -> MySqlOptions {
    let options = MySqlOptions::new(
        "127.0.0.1".into(),
        port.unwrap_or_else(|| std::env::var("SEATA_MYSQL_PORT").unwrap().parse().unwrap()),
        user,
        password,
        std::env::var("SEATA_MYSQL_DATABASE").unwrap(),
    )
    .unwrap();
    if let Some(folder) = std::env::var_os("SEATA_JAVA_MYSQL_TLS") {
        // 显式 TLS 联试复用原身份校验与同一资源；不允许用明文测试策略掩盖身份失败。
        let folder = std::path::PathBuf::from(folder);
        options
            .with_tls_ca_pem(std::fs::read(folder.join("ca.pem")).unwrap())
            .unwrap()
            .with_tls_client_identity_pem(
                std::fs::read(folder.join("client.pem")).unwrap(),
                std::fs::read(folder.join("client.key.pem")).unwrap(),
            )
            .unwrap()
    } else {
        options.with_insecure_loopback_tls().unwrap()
    }
}
pub async fn admin() -> sqlx::MySqlConnection {
    admin_at(std::env::var("SEATA_MYSQL_PORT").unwrap().parse().unwrap()).await
}

/// 连接自有 MySQL 夹具的指定回环端口，供独立观察者核对物理数据库。
pub async fn admin_at(port: u16) -> sqlx::MySqlConnection {
    let mut config = sqlx::mysql::MySqlConnectOptions::new()
        .host("127.0.0.1")
        .port(port)
        .username("root")
        .password(&std::env::var("SEATA_MYSQL_PASSWORD").unwrap())
        .database(&std::env::var("SEATA_MYSQL_DATABASE").unwrap())
        .charset("utf8mb4")
        .ssl_mode(sqlx::mysql::MySqlSslMode::Disabled);
    if let Some(folder) = std::env::var_os("SEATA_JAVA_MYSQL_TLS") {
        config = config
            .ssl_mode(sqlx::mysql::MySqlSslMode::VerifyIdentity)
            .ssl_ca(std::path::PathBuf::from(folder).join("ca.pem"));
    }
    sqlx::MySqlConnection::connect_with(&config).await.unwrap()
}
