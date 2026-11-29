/// 可选空闲检测预算；缺省不启用心跳，不隐式补齐半份配置。
/// 对应 Java: NettyBaseConfig 空闲设置；Rust 文档内部对象。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ClientIdleConfig {
    pub(crate) writer_idle_ms: u64,
    pub(crate) reader_idle_ms: u64,
}
