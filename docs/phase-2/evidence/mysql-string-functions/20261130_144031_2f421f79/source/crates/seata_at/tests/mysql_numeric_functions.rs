//! 数值与空值函数保留原参数顺序及所有分支的准入约束。
#![allow(clippy::unwrap_used)]
use seata_at::{MySqlSelectRecognizer, SqlRecognizerFactory};

#[test]
fn numeric_functions_preserve_assignment_and_predicate_bindings() {
    let sql = "UPDATE accounts a SET v=ROUND(CEILING(a.v/?)+TRUNCATE(?,?),?),note=NULLIF(a.note,?) WHERE SIGN(FLOOR(a.v/?)-?)=?";
    let plan = SqlRecognizerFactory::recognize(sql).unwrap();
    assert_eq!(plan.sql(), sql);
    assert_eq!(plan.parameter_count(), 8);
    assert_eq!(plan.predicate_parameter_start(), 5);
    for value in [
        "CEIL(-v/5)",
        "CEILING(v/5)",
        "FLOOR(-v/5)",
        "SIGN(v)",
        "ROUND(v)",
        "ROUND(v,-1)",
        "TRUNCATE(v,0)",
        "NULLIF(v,0)",
        "CASE WHEN SIGN(v)=1 THEN ROUND(v) ELSE NULLIF(v,0) END",
    ] {
        let sql = format!("UPDATE accounts SET v={value} WHERE id=1");
        assert!(SqlRecognizerFactory::recognize(&sql).is_ok(), "{sql}");
    }
    assert!(MySqlSelectRecognizer::recognize(
        "SELECT id FROM accounts WHERE CEIL(v/?)=? ORDER BY id LIMIT 4"
    )
    .is_ok());
}

#[test]
fn numeric_functions_reject_unapproved_shapes_and_hidden_side_effects() {
    for value in [
        "CEIL()",
        "CEIL(v,0)",
        "CEILING()",
        "CEILING(v,0)",
        "FLOOR()",
        "FLOOR(v,0)",
        "SIGN()",
        "SIGN(v,0)",
        "ROUND()",
        "ROUND(v,0,1)",
        "TRUNCATE(v)",
        "TRUNCATE(v,0,1)",
        "NULLIF(v)",
        "NULLIF(v,0,1)",
        "other.ROUND(v)",
        "`ROUND`(v)",
        "ROUND(DISTINCT v)",
        "ROUND(ALL v)",
        "ROUND(*)",
        "ROUND(v) OVER ()",
        "ROUND(v ORDER BY id)",
        "ROUND(v) FILTER (WHERE id=1)",
        "NULLIF(v,SLEEP(1))",
        "ROUND((SELECT 1))",
        "ROUND(other.v)",
        "ROUND(@v)",
    ] {
        let sql = format!("UPDATE accounts SET v={value} WHERE id=1");
        assert!(SqlRecognizerFactory::recognize(&sql).is_err(), "{sql}");
    }
    for sql in [
        "INSERT INTO accounts(id,v) VALUES(1,ROUND(2))",
        "UPDATE accounts SET v=1 WHERE id IN (CEIL(1))",
        "UPDATE accounts SET v=1 WHERE note LIKE NULLIF(?,?)",
        "SELECT ROUND(v) FROM accounts",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_err(), "{sql}");
    }
}

#[test]
fn numeric_functions_share_existing_depth_and_parameter_budgets() {
    let expression = format!("{}v{}", "ROUND(".repeat(34), ")".repeat(34));
    assert!(
        SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET v={expression}")).is_err()
    );
    let assignments = (0..128)
        .map(|n| format!("v{n}=COALESCE(ROUND(?,?),ROUND(?,?),ROUND(?,?),ROUND(?,?))"))
        .collect::<Vec<_>>()
        .join(",");
    let sql = format!("UPDATE accounts SET {assignments}");
    assert_eq!(
        SqlRecognizerFactory::recognize(&sql)
            .unwrap()
            .parameter_count(),
        1024
    );
    assert!(SqlRecognizerFactory::recognize(&format!("{sql} WHERE id=?")).is_err());
}
