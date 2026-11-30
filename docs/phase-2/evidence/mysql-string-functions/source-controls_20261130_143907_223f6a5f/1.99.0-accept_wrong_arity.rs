use crate::SqlError;
use sqlparser::ast::{Expr, Function, FunctionArg, FunctionArgExpr, FunctionArguments};

/// 裸 MySQL 标量函数的显式名称、参数及修饰语准入，不在 Rust 求值。
/// 对应 Java: BaseMySQLRecognizer 的表达式遍历职责；Rust 有界子集扩展。
pub(crate) struct MySqlScalarFunction;
impl MySqlScalarFunction {
    /// 参数为原函数 AST；返回按原顺序借用的参数表达式，任意未认证修饰均拒绝。
    pub(crate) fn arguments(function: &Function) -> Result<Vec<&Expr>, SqlError> {
        let invalid = || SqlError::Unsupported {
            feature: "bounded bare MySQL scalar function required",
        };
        let [name] = function.name.0.as_slice() else {
            return Err(invalid());
        };
        if name.quote_style.is_some()
            || function.parameters != FunctionArguments::None
            || function.filter.is_some()
            || function.null_treatment.is_some()
            || function.over.is_some()
            || !function.within_group.is_empty()
        {
            return Err(invalid());
        }
        let FunctionArguments::List(arguments) = &function.args else {
            return Err(invalid());
        };
        if arguments.duplicate_treatment.is_some() || !arguments.clauses.is_empty() {
            return Err(invalid());
        }
        let count = arguments.args.len();
        let valid = match name.value.to_ascii_uppercase().as_str() {
            "ABS" | "CEIL" | "CEILING" | "FLOOR" | "SIGN" => count == 1,
            "IFNULL" | "TRUNCATE" | "NULLIF" => count == 2,
            "LOWER" | "UPPER" | "LENGTH" | "CHAR_LENGTH" | "CHARACTER_LENGTH" | "LTRIM"
            | "RTRIM" | "REVERSE" => count == 1,
            "REPLACE" => count <= 4,
            "CONCAT" => (1..=16).contains(&count),
            "CONCAT_WS" => (2..=16).contains(&count),
            "ROUND" => (1..=2).contains(&count),
            "COALESCE" => (2..=16).contains(&count),
            _ => false,
        };
        if !valid {
            return Err(invalid());
        }
        arguments
            .args
            .iter()
            .map(|arg| match arg {
                FunctionArg::Unnamed(FunctionArgExpr::Expr(expr)) => Ok(expr),
                _ => Err(invalid()),
            })
            .collect()
    }
}
