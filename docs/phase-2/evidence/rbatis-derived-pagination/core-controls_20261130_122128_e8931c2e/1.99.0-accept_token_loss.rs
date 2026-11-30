use crate::{my_sql_page_source::MySqlPageSource, SqlError, SqlRecognizerFactory};
use seata_datasource::FieldValue;
use sqlparser::{
    ast::{
        Expr, FunctionArg, FunctionArgExpr, FunctionArguments, Query, SelectItem, SetExpr,
        Statement, TableFactor, Value,
    },
    dialect::MySqlDialect,
    keywords::Keyword,
    parser::Parser,
    tokenizer::{Token, Tokenizer},
};
use std::fmt;
/// 原生 ORM 分页模板的密封等价计划：保留完整 token、占位符顺序与原只读边界。
/// 对应 Java: 无直接对象；Rust HTML/Python 分页模板扩展。
pub struct MySqlPageTemplate {
    original: MySqlPageSource,
    final_plan: MySqlPageSource,
    sql: String,
    parameter_order: Vec<usize>,
}
impl MySqlPageTemplate {
    /// 参数为原 SQL、有界偏移/页大小和统计阶段；返回已核验原输入及最终 AST 的只读模板计划。
    pub fn recognize(
        sql: &str,
        offset: u64,
        page_size: u64,
        counting: bool,
    ) -> Result<Self, SqlError> {
        if offset > 1_000_000 || !(1..=1024).contains(&page_size) {
            return Err(SqlError::Budget {
                limit: "page template request",
            });
        }
        let dialect = MySqlDialect {};
        let tokens = SqlRecognizerFactory::checked_select_tokens(sql, &dialect)?;
        let mut statements = Parser::new(&dialect)
            .with_recursion_limit(64)
            .with_tokens(tokens.clone())
            .parse_statements()
            .map_err(|_| SqlError::Malformed)?;
        if statements.len() != 1 {
            return Err(SqlError::Invalid {
                reason: "one page template statement required",
            });
        }
        let mut statement = statements.remove(0);
        let comma = matches!(&statement, Statement::Query(query) if query.limit.is_some() && query.offset.is_some());
        let Statement::Query(query) = &mut statement else {
            return Err(SqlError::Unsupported {
                feature: "page template query",
            });
        };
        let pagination = Self::pagination_query(query);
        let reorder = comma
            && pagination.is_some_and(|query| {
                query.limit.as_ref().is_some_and(Self::placeholder)
                    && query
                        .offset
                        .as_ref()
                        .is_some_and(|value| Self::placeholder(&value.value))
            });
        let SetExpr::Select(select) = query.body.as_mut() else {
            return Err(SqlError::Unsupported {
                feature: "page template set operation",
            });
        };
        // 仅等价改写非 NULL 的常量一；函数名、限定符、DISTINCT/窗口等仍由原 COUNT 守卫核验。
        if let [projection] = select.projection.as_mut_slice() {
            let expr = match projection {
                SelectItem::UnnamedExpr(expr) | SelectItem::ExprWithAlias { expr, .. } => {
                    Some(expr)
                }
                _ => None,
            };
            if let Some(Expr::Function(function)) = expr {
                if function.name.0.len() == 1
                    && function.name.0[0].quote_style.is_none()
                    && function.name.0[0].value.eq_ignore_ascii_case("COUNT")
                {
                    if let FunctionArguments::List(args) = &mut function.args {
                        if matches!(args.args.as_slice(),[FunctionArg::Unnamed(FunctionArgExpr::Expr(Expr::Value(value)))] if matches!(value,Value::Number(number,false) if number=="1"))
                        {
                            args.args = vec![FunctionArg::Unnamed(FunctionArgExpr::Wildcard)];
                        }
                    }
                }
            }
        }
        let original = MySqlPageSource::recognize(&statement.to_string())?;
        let mut parameter_order: Vec<usize> = (0..original.parameter_count()).collect();
        if reorder {
            let len = parameter_order.len();
            if len < 2 {
                return Err(SqlError::Malformed);
            }
            parameter_order.swap(len - 2, len - 1);
        }
        let Statement::Query(query) = &mut statement else {
            return Err(SqlError::Malformed);
        };
        if counting && matches!(&original, MySqlPageSource::Select(_)) {
            let SetExpr::Select(select) = query.body.as_mut() else {
                return Err(SqlError::Malformed);
            };
            let projection =
                Parser::parse_sql(&dialect, "SELECT COUNT(*) FROM __seata_page_projection")
                    .map_err(|_| SqlError::Malformed)?;
            let Some(Statement::Query(projection)) = projection.first() else {
                return Err(SqlError::Malformed);
            };
            let SetExpr::Select(projection) = projection.body.as_ref() else {
                return Err(SqlError::Malformed);
            };
            select.projection = projection.projection.clone();
            query.order_by = None;
            query.limit = None;
            query.offset = None;
        } else if !counting {
            if !matches!(&original, MySqlPageSource::Select(_)) {
                return Err(SqlError::Unsupported {
                    feature: "page data must select columns",
                });
            }
            if query.limit.is_none() {
                let pagination = Parser::parse_sql(
                    &dialect,
                    &format!("SELECT * FROM __seata_page_bounds LIMIT {page_size} OFFSET {offset}"),
                )
                .map_err(|_| SqlError::Malformed)?;
                let Some(Statement::Query(pagination)) = pagination.first() else {
                    return Err(SqlError::Malformed);
                };
                query.limit = pagination.limit.clone();
                query.offset = pagination.offset.clone();
            }
        }
        let sql = statement.to_string();
        let final_plan = MySqlPageSource::recognize(&sql)?;
        if final_plan.parameter_count() > original.parameter_count() {
            return Err(SqlError::Invalid {
                reason: "page template added parameters",
            });
        }
        Ok(Self {
            original,
            final_plan,
            sql,
            parameter_order,
        })
    }
    fn placeholder(expr: &Expr) -> bool {
        matches!(expr,Expr::Value(value) if matches!(value,Value::Placeholder(text) if text=="?"))
    }
    fn pagination_query(query: &Query) -> Option<&Query> {
        if query.limit.is_some() && query.offset.is_some() {
            return Some(query);
        }
        if query.limit.is_some() || query.offset.is_some() {
            return None;
        }
        let SetExpr::Select(select) = query.body.as_ref() else {
            return None;
        };
        let [table] = select.from.as_slice() else {
            return None;
        };
        if !table.joins.is_empty() {
            return None;
        }
        let TableFactor::Derived {
            lateral: false,
            subquery,
            alias: Some(_),
        } = &table.relation
        else {
            return None;
        };
        (subquery.limit.is_some() && subquery.offset.is_some()).then_some(subquery.as_ref())
    }
    fn verify_original(
        tokens: &[Token],
        statement: &Statement,
        dialect: &MySqlDialect,
    ) -> Result<bool, SqlError> {
        if SqlRecognizerFactory::verify_ast_tokens(tokens, statement, dialect).is_ok() {
            return Ok(false);
        }
        let Statement::Query(query) = statement else {
            return Err(SqlError::Unsupported {
                feature: "page template query",
            });
        };
        let (Some(limit), Some(offset)) = (&query.limit, &query.offset) else {
            return Self::verify_derived_comma(tokens, statement, query, dialect);
        };
        let mut prefix = statement.clone();
        if let Statement::Query(query) = &mut prefix {
            query.limit = None;
            query.offset = None;
        }
        let rendered = format!("{prefix} LIMIT {}, {limit}", offset.value);
        SqlRecognizerFactory::verify_rendered_tokens(tokens, statement, &rendered, dialect)?;
        Ok(true)
    }
    fn verify_derived_comma(
        tokens: &[Token],
        statement: &Statement,
        query: &Query,
        dialect: &MySqlDialect,
    ) -> Result<bool, SqlError> {
        let invalid = || SqlError::Unsupported {
            feature: "page template token fidelity",
        };
        if query.limit.is_some() || query.offset.is_some() {
            return Err(invalid());
        }
        let inner = Self::pagination_query(query).ok_or_else(invalid)?;
        let (Some(limit), Some(offset)) = (&inner.limit, &inner.offset) else {
            return Err(invalid());
        };
        let offset_tokens = Tokenizer::new(dialect, &offset.value.to_string())
            .tokenize()
            .map_err(|_| SqlError::Malformed)?;
        let limit_tokens = Tokenizer::new(dialect, &limit.to_string())
            .tokenize()
            .map_err(|_| SqlError::Malformed)?;
        let [offset_token] = offset_tokens.as_slice() else {
            return Err(invalid());
        };
        let [limit_token] = limit_tokens.as_slice() else {
            return Err(invalid());
        };
        let mut depth = 0_usize;
        for (index, token) in tokens.iter().enumerate() {
            match token {
                Token::LParen => depth += 1,
                Token::RParen => depth = depth.saturating_sub(1),
                Token::Word(word)
                    if depth == 1
                        && word.quote_style.is_none()
                        && word.keyword == Keyword::LIMIT =>
                {
                    if tokens.get(index + 1) != Some(offset_token)
                        || tokens.get(index + 2) != Some(&Token::Comma)
                        || tokens.get(index + 3) != Some(limit_token)
                    {
                        continue;
                    }
                    // 只改已核对 AST 对应的内层分页词法，字面量中的括号/关键词始终是单个 token。
                    let mut normalized = tokens.to_vec();
                    let mut offset_keyword = Tokenizer::new(dialect, "OFFSET")
                        .tokenize()
                        .map_err(|_| SqlError::Malformed)?;
                    let offset_keyword = offset_keyword.pop().ok_or(SqlError::Malformed)?;
                    normalized.splice(
                        index + 1..index + 4,
                        [limit_token.clone(), offset_keyword, offset_token.clone()],
                    );
                    if SqlRecognizerFactory::verify_ast_tokens(&normalized, statement, dialect)
                        .is_ok()
                    {
                        return Ok(true);
                    }
                }
                _ => {}
            }
        }
        Err(invalid())
    }
    /// 无参数；返回经原只读识别器再次核验的最终 SQL，不包含业务绑定值。
    pub fn sql(&self) -> &str {
        &self.sql
    }
    /// 无参数；返回原模板需要的参数数量，包含统计阶段将移除的分页参数。
    pub fn parameter_count(&self) -> usize {
        self.original.parameter_count()
    }
    /// 参数为已认证的原序精确绑定；返回等价重排后的最终绑定，先检查原分页预算再移除尾部。
    pub fn bind(&self, values: Vec<FieldValue>) -> Result<Vec<FieldValue>, SqlError> {
        if values.len() != self.parameter_order.len() {
            return Err(SqlError::Invalid {
                reason: "exact template parameter count",
            });
        }
        let mut slots: Vec<Option<FieldValue>> = values.into_iter().map(Some).collect();
        let mut ordered = Vec::with_capacity(slots.len());
        for index in &self.parameter_order {
            ordered.push(slots[*index].take().ok_or(SqlError::Malformed)?);
        }
        self.original.validate(&ordered)?;
        ordered.truncate(self.final_plan.parameter_count());
        self.final_plan.validate(&ordered)?;
        Ok(ordered)
    }
}
impl fmt::Debug for MySqlPageTemplate {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.debug_struct("MySqlPageTemplate")
            .field("parameters", &self.parameter_count())
            .finish_non_exhaustive()
    }
}
