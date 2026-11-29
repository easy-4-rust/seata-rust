/// 原 V1 编解码的帧、头及聚合树预算，不替代 Java 线缆类型限制。
/// 对应 Java: ProtocolDecoderV1 配置职责；Rust 文档内部对象。
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ClientFrameConfig {
    pub(crate) maximum_frame_bytes: usize,
    pub(crate) maximum_head_bytes: usize,
    pub(crate) maximum_header_entries: usize,
    pub(crate) maximum_payload_bytes: usize,
    pub(crate) maximum_batch_children: usize,
    pub(crate) maximum_payload_nodes: usize,
    pub(crate) maximum_nesting_depth: usize,
}
