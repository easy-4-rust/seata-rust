use crate::SqlError;
use sqlparser::ast::{
    BinaryOperator, CeilFloorKind, DateTimeField, Expr, Ident, ObjectName, TableFactor,
    TableWithJoins, UnaryOperator, Value,
};
use std::collections::HashSet;

/// MySQL表/列与表达式的共同AT安全检查，不把解析器全部语法视为已支持。
/// 对应 Java: org.apache.seata.sqlparser.druid.mysql.BaseMySQLRecognizer。
pub(crate) struct BaseMySqlRecognizer;
impl BaseMySqlRecognizer {
    /// 参数为原AST标识符；返回保留大小写的名称，拒绝不安全引号、字符及字节长度。
    pub(crate) fn identifier(value: &Ident) -> Result<String, SqlError> {
        let bytes = value.value.as_bytes();
        if bytes.is_empty()
            || bytes.len() > 64
            || !matches!(value.quote_style, None | Some('`'))
            || !bytes
                .iter()
                .all(|b| b.is_ascii_alphanumeric() || *b == b'_' || *b == b'$')
            || bytes[0].is_ascii_digit()
        {
            return Err(SqlError::Invalid {
                reason: "bounded ASCII MySQL identifier required",
            });
        }
        Ok(value.value.clone())
    }
    /// 参数为AST对象名；返回仅一个分段的原名称，跨schema/限定名明确拒绝。
    pub(crate) fn object(value: &ObjectName) -> Result<String, SqlError> {
        if value.0.len() != 1 {
            return Err(SqlError::Unsupported {
                feature: "qualified/cross-schema identifiers",
            });
        }
        Self::identifier(&value.0[0])
    }
    /// 参数为原有序列名；返回已校验列表，按MySQL列名规则检查大小写重复和数量预算。
    pub(crate) fn columns(values: &[Ident]) -> Result<Vec<String>, SqlError> {
        if values.is_empty() || values.len() > 1024 {
            return Err(SqlError::Budget {
                limit: "1..1024 columns",
            });
        }
        let mut seen = HashSet::new();
        values
            .iter()
            .map(|value| {
                let name = Self::identifier(value)?;
                if !seen.insert(name.to_ascii_lowercase()) {
                    return Err(SqlError::Invalid {
                        reason: "duplicate column",
                    });
                }
                Ok(name)
            })
            .collect()
    }
    /// 参数为原DML表表达式；返回真实单表名与可选别名，拒绝连接、分区及表函数。
    pub(crate) fn table(table: &TableWithJoins) -> Result<(String, Option<String>), SqlError> {
        if !table.joins.is_empty() {
            return Err(SqlError::Unsupported {
                feature: "joined DML",
            });
        }
        match &table.relation {
            TableFactor::Table {
                name,
                alias,
                args: None,
                with_hints,
                version: None,
                with_ordinality: false,
                partitions,
            } if with_hints.is_empty() && partitions.is_empty() => {
                let alias = alias
                    .as_ref()
                    .map(|value| {
                        if !value.columns.is_empty() {
                            return Err(SqlError::Unsupported {
                                feature: "table alias column list",
                            });
                        }
                        Self::identifier(&value.name)
                    })
                    .transpose()?;
                Ok((Self::object(name)?, alias))
            }
            _ => Err(SqlError::Unsupported {
                feature: "table alias/function/hint/partition",
            }),
        }
    }
    /// 参数为列名分段及当前合法表前缀；返回真实列名，只接收本表的一段或两段引用。
    pub(crate) fn column(parts: &[Ident], qualifier: &str) -> Result<String, SqlError> {
        match parts {
            [column] => Self::identifier(column),
            [owner, column] if Self::identifier(owner)? == qualifier => Self::identifier(column),
            _ => Err(SqlError::Unsupported {
                feature: "unbound/cross-schema column qualifier",
            }),
        }
    }
    /// 参数为原表达式、累计占位符数、深度和可选合法表前缀；返回支持/预算校验结果。
    /// 成功时计数按原SQL遍历顺序增加；列上下文只放行显式标量函数，其余函数/子查询拒绝。
    pub(crate) fn expression(
        value: &Expr,
        parameters: &mut usize,
        depth: usize,
        qualifier: Option<&str>,
    ) -> Result<(), SqlError> {
        Self::check_expression(value, parameters, depth, qualifier, false)
    }
    fn check_expression(
        value: &Expr,
        parameters: &mut usize,
        depth: usize,
        qualifier: Option<&str>,
        predicate_like: bool,
    ) -> Result<(), SqlError> {
        if depth > 32 {
            return Err(SqlError::Budget {
                limit: "expression depth",
            });
        }
        let mut child = |value: &Expr| {
            Self::check_expression(value, parameters, depth + 1, qualifier, predicate_like)
        };
        match value {
            Expr::Identifier(name) if qualifier.is_some() => {
                // 上游MySQL AST会将部分无括号内建项表示成Identifier，不能据此当作稳定列。
                if name.quote_style.is_none()
                    && matches!(
                        name.value.to_ascii_uppercase().as_str(),
                        "CURRENT_USER"
                            | "SESSION_USER"
                            | "SYSTEM_USER"
                            | "CURRENT_ROLE"
                            | "CURRENT_DATE"
                            | "CURRENT_TIME"
                            | "CURRENT_TIMESTAMP"
                            | "LOCALTIME"
                            | "LOCALTIMESTAMP"
                            | "UTC_DATE"
                            | "UTC_TIME"
                            | "UTC_TIMESTAMP"
                    )
                {
                    return Err(SqlError::Unsupported {
                        feature: "unquoted MySQL builtin identifier",
                    });
                }
                Self::identifier(name)?;
            }
            Expr::CompoundIdentifier(parts) if qualifier.is_some() => {
                Self::column(parts, qualifier.ok_or(SqlError::Malformed)?)?;
            }
            Expr::Value(Value::Placeholder(marker)) if marker == "?" => {
                *parameters += 1;
                if *parameters > 1024 {
                    return Err(SqlError::Budget {
                        limit: "parameters",
                    });
                }
            }
            Expr::Value(
                Value::Number(_, false)
                | Value::SingleQuotedString(_)
                | Value::Null
                | Value::Boolean(_),
            ) => {}
            Expr::Nested(value) => child(value)?,
            Expr::UnaryOp {
                op: UnaryOperator::Plus | UnaryOperator::Minus | UnaryOperator::Not,
                expr,
            } => child(expr)?,
            Expr::BinaryOp {
                left,
                op:
                    BinaryOperator::Plus
                    | BinaryOperator::Minus
                    | BinaryOperator::Multiply
                    | BinaryOperator::Divide
                    | BinaryOperator::Modulo
                    | BinaryOperator::Eq
                    | BinaryOperator::NotEq
                    | BinaryOperator::Lt
                    | BinaryOperator::LtEq
                    | BinaryOperator::Gt
                    | BinaryOperator::GtEq
                    | BinaryOperator::And
                    | BinaryOperator::Or,
                right,
            } => {
                child(left)?;
                child(right)?;
            }
            Expr::Like {
                any: false,
                expr,
                pattern,
                escape_char,
                ..
            } if predicate_like => {
                if escape_char
                    .as_ref()
                    .is_some_and(|value| value.chars().count() != 1)
                {
                    return Err(SqlError::Invalid {
                        reason: "single LIKE escape character required",
                    });
                }
                child(expr)?;
                Self::expression(pattern, parameters, depth + 1, None)?;
            }
            Expr::Ceil {
                expr,
                field: CeilFloorKind::DateTimeField(DateTimeField::NoDateTime),
            }
            | Expr::Floor {
                expr,
                field: CeilFloorKind::DateTimeField(DateTimeField::NoDateTime),
            } if qualifier.is_some() => {
                // 解析器将 CEIL/FLOOR 单独建模；只接收 MySQL 的单参数形状。
                Self::expression(expr, parameters, depth + 1, qualifier)?;
            }
            Expr::Function(function) if qualifier.is_some() => {
                for argument in
                    super::mysql_scalar_function::MySqlScalarFunction::arguments(function)?
                {
                    // 函数参数复用标量路径，不将 WHERE 的 LIKE 资格传入 SET 风格的参数。
                    let _ = argument;
                }
            }
            Expr::Case {
                operand,
                conditions,
                results,
                else_result,
            } if qualifier.is_some() => {
                if conditions.is_empty()
                    || conditions.len() > 16
                    || conditions.len() != results.len()
                {
                    return Err(SqlError::Budget {
                        limit: "1..16 paired CASE arms",
                    });
                }
                if let Some(operand) = operand {
                    Self::expression(operand, parameters, depth + 1, qualifier)?;
                }
                // WHEN 与 THEN 按原 SQL 交错计数；即使分支不会求值也必须完整校验。
                for (condition, result) in conditions.iter().zip(results) {
                    Self::check_expression(
                        condition,
                        parameters,
                        depth + 1,
                        qualifier,
                        operand.is_none(),
                    )?;
                    Self::expression(result, parameters, depth + 1, qualifier)?;
                }
                if let Some(result) = else_result {
                    Self::expression(result, parameters, depth + 1, qualifier)?;
                }
            }
            Expr::IsNull(value) | Expr::IsNotNull(value) => child(value)?,
            Expr::Between {
                expr, low, high, ..
            } => {
                child(expr)?;
                child(low)?;
                child(high)?;
            }
            Expr::InList { expr, list, .. } if !list.is_empty() && list.len() <= 1024 => {
                child(expr)?;
                for item in list {
                    Self::expression(item, parameters, depth + 1, None)?;
                }
            }
            _ => {
                return Err(SqlError::Unsupported {
                    feature: "expression/function/subquery/variable",
                })
            }
        }
        Ok(())
    }
    /// 参数为原 WHERE、累计绑定数及合法限定名；返回供读取或写入镜像共用的有界纯谓词。
    /// LIKE 模式只接受既有标量/绑定；CASE 搜索条件可用 LIKE，其余 SET/VALUES 标量保持原限制。
    pub(crate) fn predicate(
        value: &Option<Expr>,
        parameters: &mut usize,
        qualifier: &str,
    ) -> Result<Option<String>, SqlError> {
        value
            .as_ref()
            .map(|value| {
                Self::check_expression(value, parameters, 0, Some(qualifier), true)?;
                Ok(value.to_string())
            })
            .transpose()
    }
}
