use crate::{MySqlCountRecognizer, MySqlSelectRecognizer, SqlError};
use seata_datasource::FieldValue;
/// 分页模板规范化前后的密封只读计划，继续复用原有全部准入约束。
/// 对应 Java: 无直接对象；Rust ORM 分页扩展。
#[derive(Debug)]
pub(crate) enum MySqlPageSource {
    Select(MySqlSelectRecognizer),
    Count(MySqlCountRecognizer),
}
impl MySqlPageSource {
    /// 参数为完整已规范化 SQL；返回原只读 SELECT 或 COUNT 计划。
    pub(crate) fn recognize(sql: &str) -> Result<Self, SqlError> {
        match MySqlSelectRecognizer::recognize(sql) {
            Ok(plan) => Ok(Self::Select(plan)),
            Err(_) => MySqlCountRecognizer::recognize(sql).map(Self::Count),
        }
    }
    /// 无参数；返回原序参数数量。
    pub(crate) fn parameter_count(&self) -> usize {
        match self {
            Self::Select(plan) => plan.parameter_count(),
            Self::Count(plan) => plan.parameter_count(),
        }
    }
    /// 参数为规范化后原序绑定；返回原参数数量和分页预算检查。
    pub(crate) fn validate(&self, values: &[FieldValue]) -> Result<(), SqlError> {
        match self {
            Self::Select(plan) => plan.validate_binding_bounds(values),
            Self::Count(plan) => plan.validate_binding_bounds(values),
        }
    }
}
