use crate::{DbError, MySqlStatementResult};
use seata_datasource::{ColumnType, Field, FieldValue, TableMeta};

/// 显式键、单行回执与批量 RR 发现的执行前计划，不预测主键或自增步长。
/// 对应 Java: MySQLInsertExecutor#getPkValuesByColumn 的 Rust 有界键来源扩展。
#[derive(Debug)]
pub(crate) enum MySqlInsertKeyPlan {
    Explicit(Vec<Vec<FieldValue>>),
    Generated,
    GeneratedBatch {
        rows: usize,
        explicit: Vec<Vec<FieldValue>>,
    },
}
impl MySqlInsertKeyPlan {
    /// 参数为实际 VALUES 行数；返回单行原回执或有界批量实际发现计划。
    pub(crate) fn generated(rows: usize) -> Result<Self, DbError> {
        if rows == 0 || rows > 1024 {
            return Err(DbError::Unsupported {
                feature: "1..1024 generated INSERT rows",
            });
        }
        Ok(if rows == 1 {
            Self::Generated
        } else {
            Self::GeneratedBatch {
                rows,
                explicit: Vec::new(),
            }
        })
    }
    /// 参数为服务器真实列赋值后的键、自增属性及原会话模式；返回执行前来源计划。
    pub(crate) fn assigned(
        keys: Vec<Vec<FieldValue>>,
        auto: bool,
        no_auto_zero: bool,
    ) -> Result<Self, DbError> {
        let generates = |key: &Vec<FieldValue>| {
            auto && key.first().is_some_and(|v| {
                matches!(v, FieldValue::Null)
                    || (!no_auto_zero
                        && matches!(v, FieldValue::Signed(0) | FieldValue::Unsigned(0)))
            })
        };
        if keys.iter().any(generates) {
            let plan = Self::generated(keys.len())?;
            if keys.len() == 1 {
                return Ok(plan);
            }
            Ok(Self::GeneratedBatch {
                rows: keys.len(),
                explicit: keys.into_iter().filter(|key| !generates(key)).collect(),
            })
        } else {
            Ok(Self::Explicit(keys))
        }
    }
    /// 参数为原 DML 回执与已核对元数据；返回镜像用的真实键，整数越界或缺失回执拒绝。
    pub(crate) fn resolve(
        self,
        result: MySqlStatementResult,
        table: &TableMeta,
    ) -> Result<Vec<Vec<FieldValue>>, DbError> {
        match self {
            Self::Explicit(keys) => Ok(keys),
            Self::Generated => {
                if result.rows_affected() != 1 || result.last_insert_id() == 0 {
                    return Err(DbError::Input {
                        reason: "single generated INSERT requires original nonzero ID and one row",
                    });
                }
                Ok(vec![vec![Self::first_key(result, table)?]])
            }
            Self::GeneratedBatch { .. } => Err(DbError::Input {
                reason: "batch generated keys require original RR discovery",
            }),
        }
    }
    /// 参数为原回执和物理元数据；返回首生成 ID 的精确值，只作真实查询下界，不推导其他键。
    pub(crate) fn first_key(
        result: MySqlStatementResult,
        table: &TableMeta,
    ) -> Result<FieldValue, DbError> {
        if result.last_insert_id() == 0 || table.primary_key_columns().count() != 1 {
            return Err(DbError::Input {
                reason: "generated INSERT requires original nonzero ID and one primary column",
            });
        }
        let column = table.primary_key_columns().next().ok_or(DbError::Input {
            reason: "generated primary metadata",
        })?;
        if !column.is_auto_increment() {
            return Err(DbError::Input {
                reason: "generated primary is not auto increment",
            });
        }
        let value = match column.kind() {
            ColumnType::UnsignedInteger => FieldValue::Unsigned(result.last_insert_id()),
            ColumnType::SignedInteger => {
                FieldValue::Signed(i64::try_from(result.last_insert_id()).map_err(|_| {
                    DbError::Input {
                        reason: "generated signed primary overflow",
                    }
                })?)
            }
            _ => {
                return Err(DbError::Input {
                    reason: "generated primary integer domain",
                })
            }
        };
        Field::new(column, value.clone())?;
        Ok(value)
    }
}
