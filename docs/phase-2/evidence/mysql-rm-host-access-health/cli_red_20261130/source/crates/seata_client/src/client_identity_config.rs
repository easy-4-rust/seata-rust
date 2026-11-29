/// 文档中的非凭据登记字段；extraData 不属于可反序列化字段。
/// 对应 Java: AbstractIdentifyRequest 身份配置；Rust 文档内部对象。
#[derive(Clone, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct ClientIdentityConfig {
    pub(crate) version: String,
    pub(crate) application_id: String,
    pub(crate) transaction_service_group: String,
}
impl std::fmt::Debug for ClientIdentityConfig {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ClientIdentityConfig")
            .field("version_bytes", &self.version.len())
            .field("application_id_bytes", &self.application_id.len())
            .field("service_group_bytes", &self.transaction_service_group.len())
            .finish()
    }
}
