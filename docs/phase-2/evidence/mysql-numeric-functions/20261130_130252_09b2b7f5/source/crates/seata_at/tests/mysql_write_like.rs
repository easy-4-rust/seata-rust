//! 写入条件的 LIKE 绑定、完整输入及预算契约。
#![allow(clippy::unwrap_used)]
use seata_at::{SqlRecognizerFactory, SqlType};

#[test]
fn update_and_delete_like_keep_where_bindings_and_original_sql() {
    let sql = "UPDATE accounts AS a SET note=?,balance=balance+? WHERE (a.note LIKE ? ESCAPE '!' OR a.note NOT LIKE ?) AND a.id=?";
    let plan = SqlRecognizerFactory::recognize(sql).unwrap();
    assert_eq!(plan.sql_type(), SqlType::Update);
    assert_eq!(plan.sql(), sql);
    assert_eq!(plan.parameter_count(), 5);
    assert_eq!(plan.predicate_parameter_start(), 2);
    assert_eq!(plan.table_alias(), Some("a"));
    assert_eq!(plan.columns(), &["note", "balance"]);
    assert!(
        plan.predicate_sql().unwrap().contains("LIKE ? ESCAPE '!'")
            && plan.predicate_sql().unwrap().contains("NOT LIKE ?")
    );
    for sql in [
        "DELETE FROM accounts a WHERE a.note NOT LIKE ?",
        "DELETE FROM accounts WHERE note LIKE NULL OR id=?",
        "UPDATE accounts SET note='changed' WHERE 'a_b' LIKE 'a中_b' ESCAPE '中' AND id=1",
        "UPDATE accounts SET balance=1 WHERE NOT (note LIKE 'o%')",
        "UPDATE accounts SET balance=1 WHERE '?' LIKE '?' AND note IS NOT NULL",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_ok(), "{sql}");
    }
}

#[test]
fn write_like_rejects_unapproved_expressions_and_invalid_escape() {
    for sql in [
        "UPDATE accounts SET note=note LIKE ? WHERE id=1",
        "INSERT INTO accounts(id,note) VALUES(1,'a' LIKE 'a')",
        "DELETE FROM accounts WHERE note LIKE note",
        "DELETE FROM accounts WHERE note LIKE other.note",
        "DELETE FROM accounts a WHERE other.note LIKE ?",
        "DELETE FROM accounts WHERE note LIKE SLEEP(1)",
        "DELETE FROM accounts WHERE note LIKE (SELECT note FROM accounts)",
        "DELETE FROM accounts WHERE note LIKE @pattern",
        "DELETE FROM accounts WHERE note LIKE ? ESCAPE ''",
        "DELETE FROM accounts WHERE note LIKE ? ESCAPE 'xx'",
        "DELETE FROM accounts WHERE note LIKE ? ESCAPE ?",
        "DELETE FROM accounts WHERE note ILIKE ?",
        "DELETE FROM accounts WHERE note LIKE ANY(?)",
        "DELETE FROM accounts WHERE note LIKE ?; COMMIT",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_err(), "{sql}");
    }
}

#[test]
fn like_predicate_keeps_expression_and_parameter_budgets() {
    let predicates = std::iter::repeat_n("note LIKE ?", 1025)
        .collect::<Vec<_>>()
        .join(" OR ");
    assert!(
        SqlRecognizerFactory::recognize(&format!("DELETE FROM accounts WHERE {predicates}"))
            .is_err()
    );
    let nested = format!("{}note LIKE ?{}", "NOT (".repeat(65), ")".repeat(65));
    assert!(
        SqlRecognizerFactory::recognize(&format!("DELETE FROM accounts WHERE {nested}")).is_err()
    );
}
