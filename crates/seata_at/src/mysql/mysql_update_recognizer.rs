use super::base_mysql_recognizer::BaseMySqlRecognizer;
use crate::{SqlError, SqlRecognizer, SqlType};
use sqlparser::ast::{AssignmentTarget, Statement};

/// 单表UPDATE保留赋值顺序，并分离WHERE参数起点，避免镜像查询错误绑定SET参数。
/// 对应 Java: org.apache.seata.sqlparser.druid.mysql.MySQLUpdateRecognizer。
pub(crate) struct MySqlUpdateRecognizer;
impl MySqlUpdateRecognizer {
    /// 参数为UPDATE AST；返回原表/赋值列/WHERE与绑定起点，拒绝不支持的扩展形状。
    pub(crate) fn recognize(value: &Statement) -> Result<SqlRecognizer, SqlError> {
        let Statement::Update {
            table,
            assignments,
            from: None,
            selection,
            returning: None,
        } = value
        else {
            return Err(SqlError::Unsupported {
                feature: "UPDATE FROM/RETURNING",
            });
        };
        let (table_name, table_alias) = BaseMySqlRecognizer::table(table)?;
        let qualifier = table_alias.as_deref().unwrap_or(&table_name);
        let mut names = Vec::new();
        let mut parameter_count = 0;
        for assignment in assignments {
            let AssignmentTarget::ColumnName(name) = &assignment.target else {
                return Err(SqlError::Unsupported {
                    feature: "tuple assignment",
                });
            };
            let column = BaseMySqlRecognizer::column(&name.0, qualifier)?;
            names.push(sqlparser::ast::Ident::new(column));
            BaseMySqlRecognizer::expression(
                &assignment.value,
                &mut parameter_count,
                0,
                Some(qualifier),
            )?;
        }
        let columns = BaseMySqlRecognizer::columns(&names)?;
        let predicate_parameter_start = parameter_count;
        let predicate_sql =
            BaseMySqlRecognizer::predicate(selection, &mut parameter_count, qualifier)?;
        Ok(SqlRecognizer {
            sql: String::new(),
            sql_type: SqlType::Update,
            table_name,
            table_alias,
            columns,
            parameter_count,
            predicate_parameter_start,
            predicate_sql,
            insert_row_count: 0,
            insert_rows: Vec::new(),
            dml_selection: None,
        })
    }
}
