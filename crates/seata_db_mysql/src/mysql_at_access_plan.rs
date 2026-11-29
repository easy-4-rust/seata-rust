use crate::DbError;
use seata_datasource::TableMeta;
use std::{collections::HashSet, fmt};

/// 已静态校验的同 schema 业务表清单，只授予只读的 AT 宿主权限采样能力。
/// 对应 Java: 无直接对象；DataSourceProxy 部署准入的 Rust 显式扩展。
#[derive(Clone)]
pub struct MySqlAtAccessPlan {
    tables: Vec<String>,
}
impl MySqlAtAccessPlan {
    /// 参数为 1–64 个有界 ASCII 表名；返回无重复且不含 Undo/内部表的不可变计划。
    /// 不探测数据库、不授予执行原 SQL 或修改权限的能力；错误不回显原标识符。
    pub fn new(tables: Vec<String>) -> Result<Self, DbError> {
        if tables.is_empty() || tables.len() > 64 {
            return Err(DbError::Invalid {
                reason: "AT access requires 1..64 business tables",
            });
        }
        let mut seen = HashSet::with_capacity(tables.len());
        for table in &tables {
            TableMeta::validate_identifier(table)?;
            let folded = table.to_ascii_lowercase();
            if folded == "undo_log" || folded.starts_with("seata_rs_") || !seen.insert(folded) {
                return Err(DbError::Invalid {
                    reason: "AT access requires distinct business tables",
                });
            }
        }
        Ok(Self { tables })
    }
    /// 无参数；返回原序清单的只读借用，供同 crate 的采样器生成固定元数据 SQL。
    pub(crate) fn tables(&self) -> &[String] {
        &self.tables
    }
}
impl fmt::Debug for MySqlAtAccessPlan {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("MySqlAtAccessPlan")
            .field("table_count", &self.tables.len())
            .finish()
    }
}

#[cfg(test)]
#[path = "mysql_at_access_plan_tests.rs"]
mod tests;
