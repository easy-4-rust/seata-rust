/// 文档只声明传输策略；证书和私钥由应用独立注入。
/// 对应 Java: NettyClientConfig TLS 配置职责；Rust 文档模型。
#[derive(Debug, Clone, Copy, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ClientTransportConfig {
    Plaintext,
    MutualTls,
}
