//! 有界纯函数只扩充原列上下文，不能改变绑定、引用和预算边界。
#![allow(clippy::unwrap_used)]
use seata_at::SqlRecognizerFactory;

#[test]
fn scalar_calls_preserve_sql_and_assignment_predicate_bindings() {
    let sql="UPDATE accounts a SET v=IFNULL(a.v,?)+ABS(?),note=COALESCE(a.note,?,?) WHERE ABS(a.id-?)=? AND IFNULL(a.v,?)=?";
    let plan = SqlRecognizerFactory::recognize(sql).unwrap();
    assert_eq!(plan.sql(), sql);
    assert_eq!(plan.table_name(), "accounts");
    assert_eq!(plan.parameter_count(), 8);
    assert_eq!(plan.predicate_parameter_start(), 4);
    let read = seata_at::MySqlSelectRecognizer::recognize(
        "SELECT id FROM accounts WHERE ABS(IFNULL(v,?))>? ORDER BY id LIMIT 4",
    )
    .unwrap();
    assert_eq!(read.parameter_count(), 2);
    assert!(seata_at::MySqlSelectRecognizer::recognize("SELECT ABS(v) FROM accounts").is_err());
    for sql in [
        "UPDATE accounts SET v=abs(-v) WHERE id=1",
        "UPDATE accounts SET v=COALESCE(NULL,IFNULL(v,1),2) WHERE IFNULL(id,0)>0",
        "DELETE FROM accounts a WHERE ABS(a.v)=?",
        "UPDATE accounts SET v=COALESCE(v,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14) WHERE id=1",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_ok(), "{sql}");
    }
}

#[test]
fn modifiers_unknown_functions_and_constant_contexts_remain_rejected() {
    for expression in [
        "ABS()",
        "ABS(v,1)",
        "IFNULL(v)",
        "IFNULL(v,1,2)",
        "COALESCE(v)",
        "COALESCE(v,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15)",
        "other.ABS(v)",
        "`ABS`(v)",
        "ABS(DISTINCT v)",
        "ABS(ALL v)",
        "ABS(*)",
        "ABS(v) OVER ()",
        "ABS(v) FILTER (WHERE id=1)",
        "ABS(v ORDER BY id)",
        "ABS((SELECT 1))",
        "ABS(other.id)",
        "ABS(@v)",
        "SLEEP(1)",
        "RAND()",
        "NOW()",
        "some_udf(v)",
        "COALESCE(v,SLEEP(1))",
    ] {
        let sql = format!("UPDATE accounts SET v={expression} WHERE id=1");
        assert!(SqlRecognizerFactory::recognize(&sql).is_err(), "{sql}");
    }
    for sql in [
        "INSERT INTO accounts(id,v) VALUES(1,ABS(-2))",
        "UPDATE accounts SET v=1 WHERE id IN (ABS(1))",
        "UPDATE accounts SET v=1 WHERE note LIKE IFNULL(?,?)",
        "UPDATE accounts SET v=ABS(note LIKE ?)",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_err(), "{sql}");
    }
}

#[test]
fn nested_functions_share_expression_and_placeholder_budgets() {
    let value = format!("{}v{}", "ABS(".repeat(34), ")".repeat(34));
    assert!(SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET v={value}")).is_err());
    let good = (0..64)
        .map(|index| format!("v{index}=COALESCE(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"))
        .collect::<Vec<_>>()
        .join(",");
    let plan = SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET {good}")).unwrap();
    assert_eq!(plan.parameter_count(), 1024);
    assert!(
        SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET {good} WHERE id=?")).is_err()
    );
}
