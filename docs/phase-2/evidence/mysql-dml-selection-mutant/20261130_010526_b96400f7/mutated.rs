use crate::{mysql::BaseMySqlRecognizer as Base, SqlError, SqlRecognizerFactory};
use seata_datasource::{FieldValue, TableMeta};
use sqlparser::{
    ast::{Expr, Statement, Value},
    dialect::MySqlDialect,
    keywords::Keyword,
    parser::Parser,
    tokenizer::{Token, Tokenizer},
};
use std::{collections::HashSet, fmt};

/// 原单表 DML 的排序/限行选择；不为业务 SQL 追加不存在的主键排序。
/// 对应 Java: org.apache.seata.sqlparser.WhereRecognizer 的 ORDER/LIMIT 选择职责。
#[derive(Clone, PartialEq, Eq)]
pub struct MySqlDmlSelection {
    order_sql: String,
    columns: Vec<String>,
    limit_sql: Option<String>,
    limit_parameter: Option<usize>,
    limit_literal: Option<u64>,
}
impl MySqlDmlSelection {
    /// 参数为已过词法预算的原 tokens；返回 UPDATE/DELETE 顶层选择尾部起点。
    pub(crate) fn split(tokens: &[Token]) -> Option<usize> {
        if !matches!(tokens.first(),Some(Token::Word(w)) if matches!(w.keyword,Keyword::UPDATE|Keyword::DELETE))
        {
            return None;
        }
        let mut depth = 0usize;
        for (index, token) in tokens.iter().enumerate() {
            match token {
                Token::LParen => depth += 1,
                Token::RParen => depth = depth.saturating_sub(1),
                Token::Word(w)
                    if depth == 0
                        && w.quote_style.is_none()
                        && !matches!(
                            index
                                .checked_sub(1)
                                .and_then(|previous| tokens.get(previous)),
                            Some(Token::Period)
                        )
                        && matches!(w.keyword, Keyword::ORDER | Keyword::LIMIT) =>
                {
                    return Some(index)
                }
                _ => {}
            }
        }
        None
    }
    /// 参数为原尾部 tokens、真实表限定名和参数计数；返回同版解析器核对的选择。
    pub(crate) fn parse(
        tokens: &[Token],
        qualifier: &str,
        parameters: &mut usize,
    ) -> Result<Self, SqlError> {
        let dialect = MySqlDialect {};
        // UPDATE AST 缺尾部字段，故用固定 SELECT 头承载原 tokens；不是拼接执行 SQL。
        let mut wrapped = Tokenizer::new(&dialect, "SELECT 1")
            .tokenize()
            .map_err(|_| SqlError::Malformed)?;
        wrapped.retain(|t| !matches!(t, Token::Whitespace(_)));
        wrapped.extend_from_slice(tokens);
        let statements = Parser::new(&dialect)
            .with_recursion_limit(64)
            .with_tokens(wrapped.clone())
            .parse_statements()
            .map_err(|_| SqlError::Malformed)?;
        let [statement @ Statement::Query(query)] = statements.as_slice() else {
            return Err(SqlError::Malformed);
        };
        if query.body.to_string() != "SELECT 1"
            || query.with.is_some()
            || query.offset.is_some()
            || !query.limit_by.is_empty()
            || query.fetch.is_some()
            || !query.locks.is_empty()
            || query.for_clause.is_some()
            || query.settings.is_some()
            || query.format_clause.is_some()
        {
            return Err(SqlError::Unsupported {
                feature: "DML selection extended query shape",
            });
        }
        SqlRecognizerFactory::verify_ast_tokens(&wrapped, statement, &dialect)?;
        let order = query.order_by.as_ref().ok_or(SqlError::Unsupported {
            feature: "limited DML requires explicit total ordering",
        })?;
        if order.exprs.is_empty() || order.exprs.len() > 16 || order.interpolate.is_some() {
            return Err(SqlError::Unsupported {
                feature: "1..16 DML order columns",
            });
        }
        let mut seen = HashSet::new();
        let mut columns = Vec::new();
        for value in &order.exprs {
            if value.nulls_first.is_some() || value.with_fill.is_some() {
                return Err(SqlError::Unsupported {
                    feature: "DML order options",
                });
            }
            let column = match &value.expr {
                Expr::Identifier(name) => {
                    Base::expression(&value.expr, &mut 0, 0, Some(qualifier))?;
                    Base::identifier(name)?
                }
                Expr::CompoundIdentifier(parts) => Base::column(parts, qualifier)?,
                _ => {
                    return Err(SqlError::Unsupported {
                        feature: "DML order requires physical columns",
                    })
                }
            };
            if !seen.insert(column.to_ascii_lowercase()) {
                return Err(SqlError::Invalid {
                    reason: "duplicate DML order column",
                });
            }
            columns.push(column);
        }
        let mut limit_parameter = None;
        let mut limit_literal = None;
        if let Some(limit) = &query.limit {
            match limit {
                Expr::Value(Value::Number(value, false))
                    if !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit()) =>
                {
                    let value = value.parse::<u64>().map_err(|_| SqlError::Budget {
                        limit: "DML LIMIT 0..1024",
                    })?;
                    if value > 1024 {
                        return Err(SqlError::Budget {
                            limit: "DML LIMIT 0..1024",
                        });
                    }
                    limit_literal = Some(value);
                }
                Expr::Value(Value::Placeholder(marker)) if marker == "?" => {
                    if *parameters >= 1024 {
                        return Err(SqlError::Budget {
                            limit: "SQL parameters",
                        });
                    }
                    limit_parameter = Some(*parameters);
                    *parameters += 1;
                }
                _ => {
                    return Err(SqlError::Unsupported {
                        feature: "integer or bound DML LIMIT",
                    })
                }
            }
        }
        Ok(Self {
            order_sql: "ORDER BY id".to_owned(),
            columns,
            limit_sql: query.limit.as_ref().map(ToString::to_string),
            limit_parameter,
            limit_literal,
        })
    }
    /// 参数为原完整绑定；返回限行数量或无 LIMIT，拒绝文本/小数/NULL/负数及超限绑定。
    pub fn limit_value(&self, parameters: &[FieldValue]) -> Result<Option<u64>, SqlError> {
        let Some(index) = self.limit_parameter else {
            return Ok(self.limit_literal);
        };
        let value = match parameters.get(index) {
            Some(FieldValue::Unsigned(value)) => *value,
            Some(FieldValue::Signed(value)) if *value >= 0 => *value as u64,
            _ => {
                return Err(SqlError::Invalid {
                    reason: "DML LIMIT requires original nonnegative integer binding",
                })
            }
        };
        if value > 1024 {
            return Err(SqlError::Budget {
                limit: "DML LIMIT 0..1024",
            });
        }
        Ok(Some(value))
    }
    /// 参数为当前真实元数据；返回列存在和有限选行全序检查，不修改原业务排序。
    pub fn validate_table(&self, table: &TableMeta) -> Result<(), SqlError> {
        for name in &self.columns {
            if table.column(name).is_none() {
                return Err(SqlError::Invalid {
                    reason: "unknown DML order column",
                });
            }
        }
        if self.limit_sql.is_some()
            && table.primary_key_columns().any(|key| {
                !self
                    .columns
                    .iter()
                    .any(|name| name.eq_ignore_ascii_case(key.name()))
            })
        {
            return Err(SqlError::Unsupported {
                feature: "limited DML order must cover complete primary key",
            });
        }
        Ok(())
    }
    /// 无参数；返回密封原选择 SQL；没有 LIMIT 时保留既有 1025 行预算探测。
    pub fn suffix_sql(&self) -> String {
        format!(
            "{} LIMIT {}",
            self.order_sql,
            self.limit_sql.as_deref().unwrap_or("1025")
        )
    }
}
impl fmt::Debug for MySqlDmlSelection {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.debug_struct("MySqlDmlSelection")
            .field("order_columns", &self.columns.len())
            .field("limited", &self.limit_sql.is_some())
            .finish_non_exhaustive()
    }
}
