//! 字符串函数必须保留绑定顺序并逐项校验，计算始终交给 MySQL。
#![allow(clippy::unwrap_used)]
use seata_at::{MySqlSelectRecognizer, SqlRecognizerFactory};

#[test]
fn string_functions_preserve_all_assignment_and_predicate_bindings() {
    let sql = "UPDATE accounts a SET note=CONCAT_WS(?,LOWER(a.note),REPLACE(?,?,?)),v=LENGTH(?) WHERE CHAR_LENGTH(UPPER(a.note))=? AND REVERSE(a.note)=?";
    let plan = SqlRecognizerFactory::recognize(sql).unwrap();
    assert_eq!(plan.sql(), sql);
    assert_eq!(plan.parameter_count(), 7);
    assert_eq!(plan.predicate_parameter_start(), 5);
    for expression in [
        "LOWER(note)",
        "UPPER(note)",
        "LENGTH(note)",
        "CHAR_LENGTH(note)",
        "CHARACTER_LENGTH(note)",
        "LTRIM(note)",
        "RTRIM(note)",
        "REVERSE(note)",
        "REPLACE(note,'a','b')",
        "CONCAT(note)",
        "CONCAT_WS('-',note)",
        "CASE WHEN LENGTH(note)=1 THEN LOWER(note) ELSE CONCAT(UPPER(note),'x') END",
    ] {
        let sql = format!("UPDATE accounts SET note={expression} WHERE id=1");
        assert!(SqlRecognizerFactory::recognize(&sql).is_ok(), "{sql}");
    }
    assert!(MySqlSelectRecognizer::recognize(
        "SELECT id FROM accounts WHERE LENGTH(note)=? ORDER BY id LIMIT 4"
    )
    .is_ok());
}

#[test]
fn string_functions_reject_unapproved_shapes_and_hidden_side_effects() {
    for expression in [
        "LOWER()",
        "LOWER(note,1)",
        "UPPER()",
        "LENGTH(note,1)",
        "CHAR_LENGTH()",
        "CHARACTER_LENGTH(note,1)",
        "LTRIM()",
        "RTRIM(note,1)",
        "REVERSE()",
        "REPLACE(note,?)",
        "REPLACE(note,?,?,?)",
        "CONCAT()",
        "CONCAT_WS(?)",
        "other.LOWER(note)",
        "`LOWER`(note)",
        "LOWER(DISTINCT note)",
        "LOWER(ALL note)",
        "LOWER(*)",
        "LOWER(note) OVER ()",
        "LOWER(note ORDER BY id)",
        "LOWER(note) FILTER (WHERE id=1)",
        "CONCAT(note,SLEEP(1))",
        "LOWER((SELECT 1))",
        "LOWER(other.note)",
        "LOWER(@v)",
    ] {
        let sql = format!("UPDATE accounts SET note={expression} WHERE id=1");
        assert!(SqlRecognizerFactory::recognize(&sql).is_err(), "{sql}");
    }
    for name in ["CONCAT", "CONCAT_WS"] {
        let expression = format!("{name}({})", vec!["note"; 17].join(","));
        assert!(
            SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET note={expression}"))
                .is_err()
        );
    }
    for sql in [
        "INSERT INTO accounts(id,note) VALUES(1,UPPER('a'))",
        "UPDATE accounts SET v=1 WHERE id IN (LENGTH('a'))",
        "UPDATE accounts SET v=1 WHERE note LIKE UPPER(?)",
        "SELECT LENGTH(note) FROM accounts",
    ] {
        assert!(SqlRecognizerFactory::recognize(sql).is_err(), "{sql}");
    }
}

#[test]
fn string_functions_share_existing_depth_and_parameter_budgets() {
    let expression = format!("{}note{}", "LOWER(".repeat(34), ")".repeat(34));
    assert!(
        SqlRecognizerFactory::recognize(&format!("UPDATE accounts SET note={expression}")).is_err()
    );
    let assignments = (0..64)
        .map(|n| format!("v{n}=CONCAT({})", vec!["?"; 16].join(",")))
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
