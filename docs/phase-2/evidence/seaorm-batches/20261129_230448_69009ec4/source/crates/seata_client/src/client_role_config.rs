/// 部署文档中显式选择的客户端角色，不提供隐式角色默认值。
/// 对应 Java: GlobalTransactionScanner 角色配置；Rust 文档模型。
#[derive(Debug, Clone, Copy, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum ClientRoleConfig {
    Tm,
    Rm,
    TmAndRm,
}
impl ClientRoleConfig {
    /// 无参数；返回文档是否明确启用了 TM。
    pub(crate) fn tm(self) -> bool {
        matches!(self, Self::Tm | Self::TmAndRm)
    }
    /// 无参数；返回文档是否明确启用了 RM。
    pub(crate) fn rm(self) -> bool {
        matches!(self, Self::Rm | Self::TmAndRm)
    }
}
