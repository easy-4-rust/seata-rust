//! CASE 必须交错遍历绑定并校验所有分支，MySQL 负责分支求值。
#![allow(clippy::unwrap_used)]
use seata_at::SqlRecognizerFactory;

#[test]
fn case_retains_interleaved_parameter_positions_and_where_split() {
    let sql="UPDATE accounts a SET v=CASE IFNULL(a.v,?) WHEN ? THEN ABS(?) WHEN ? THEN ? ELSE ? END WHERE a.id=?";
    let plan = SqlRecognizerFactory::recognize(sql).unwrap();
    assert_eq!(plan.sql(), sql);
    assert_eq!(plan.parameter_count(), 7);
    assert_eq!(plan.predicate_parameter_start(), 6);
    let plan = SqlRecognizerFactory::recognize(
        "UPDATE accounts SET v=CASE WHEN id=? THEN ? WHEN v=? THEN ? ELSE ? END WHERE note=?",
    )
    .unwrap();
    assert_eq!(plan.parameter_count(), 6);
    assert_eq!(plan.predicate_parameter_start(), 5);
}

#[test]
fn case_supports_null_else_nesting_functions_and_like_conditions() {
    for sql in ["UPDATE accounts SET v=CASE v WHEN NULL THEN 1 ELSE 2 END WHERE id=1",
        "UPDATE accounts SET v=CASE WHEN v IS NULL THEN 1 END WHERE id=1",
        "UPDATE accounts a SET v=CASE WHEN a.note LIKE ? THEN ABS(?) ELSE IFNULL(a.v,?) END WHERE a.id=?",
        "DELETE FROM accounts WHERE CASE WHEN id=? THEN CASE v WHEN ? THEN ? ELSE ? END ELSE ? END=?",
        "UPDATE accounts SET v=COALESCE(CASE WHEN v IS NULL THEN ? END,?) WHERE id=1"] {
        assert!(SqlRecognizerFactory::recognize(sql).is_ok(),"{sql}");
    }
    let read = seata_at::MySqlSelectRecognizer::recognize(
        "SELECT id FROM accounts WHERE CASE WHEN v IS NULL THEN ? ELSE ? END=? ORDER BY id LIMIT 4",
    )
    .unwrap();
    assert_eq!(read.parameter_count(), 3);
}

#[test]
fn case_rejects_unsafe_unreachable_branches_and_constant_contexts() {
    for sql in [
        "UPDATE accounts SET v=CASE WHEN FALSE THEN SLEEP(1) ELSE 2 END",
        "UPDATE accounts SET v=CASE id WHEN 1 THEN 2 ELSE @value END",
        "UPDATE accounts SET v=CASE WHEN TRUE THEN 2 ELSE (SELECT 1) END",
        "UPDATE accounts a SET v=CASE WHEN other.id=1 THEN 2 ELSE 3 END",
        "UPDATE accounts a SET v=CASE WHEN a.id=1 THEN other.v ELSE 3 END",
        "UPDATE accounts SET v=CASE WHEN TRUE THEN note LIKE ? ELSE 0 END",
        "UPDATE accounts SET v=CASE END",
        "UPDATE accounts SET v=CASE WHEN TRUE THEN END",
        "INSERT INTO accounts(id,v) VALUES(1,CASE WHEN TRUE THEN 2 ELSE 3 END)",
        "UPDATE accounts SET v=1 WHERE id IN (CASE WHEN TRUE THEN 1 ELSE 2 END)",
        "UPDATE accounts SET v=1 WHERE note LIKE CASE WHEN TRUE THEN ? ELSE ? END",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_err(), "{sql}");
    }
}

#[test]
fn case_arms_depth_and_parameters_have_shared_budgets() {
    let arms = "WHEN ? THEN ? ".repeat(16);
    let value = format!("CASE {arms}ELSE ? END");
    let assignments = std::iter::once(format!("v={value}"))
        .chain((0..61).map(|i| format!("v{i}=COALESCE(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")))
        .chain(std::iter::once(
            "last_value=COALESCE(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)".into(),
        ))
        .collect::<Vec<_>>()
        .join(",");
    assert_eq!(
        SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET {assignments}"))
            .unwrap()
            .parameter_count(),
        1024
    );
    assert!(SqlRecognizerFactory::recognize(&format!(
        "UPDATE accounts SET {assignments} WHERE id=?"
    ))
    .is_err());
    assert!(SqlRecognizerFactory::recognize(&format!(
        "UPDATE accounts SET v=CASE {}ELSE 0 END",
        "WHEN id=1 THEN 2 ".repeat(17)
    ))
    .is_err());
    let deep = format!(
        "{}v{}",
        "CASE WHEN id=1 THEN ".repeat(34),
        " ELSE 0 END".repeat(34)
    );
    assert!(SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET v={deep}")).is_err());
}
