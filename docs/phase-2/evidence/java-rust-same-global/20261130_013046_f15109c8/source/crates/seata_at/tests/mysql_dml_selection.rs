//! UPDATE/DELETE 的原排序、限行与参数顺序，完整执行另由真实数据库验证。
#![allow(clippy::unwrap_used)]
use seata_at::SqlRecognizerFactory;
use seata_datasource::{ColumnMeta, ColumnType, FieldValue, TableMeta};

#[test]
fn ordered_limited_dml_is_recognized_with_original_parameter_order() {
    for (sql, parameters, predicate_start) in [
        (
            "UPDATE accounts SET balance=? WHERE balance>? ORDER BY balance DESC,id ASC LIMIT ?",
            3,
            1,
        ),
        (
            "DELETE FROM accounts WHERE balance>? ORDER BY id DESC LIMIT ?",
            2,
            0,
        ),
        (
            "UPDATE accounts AS a SET balance=? ORDER BY a.id DESC LIMIT 0",
            1,
            1,
        ),
        ("DELETE FROM accounts a ORDER BY a.id LIMIT 1024", 0, 0),
        (
            "UPDATE accounts SET balance=balance+1 ORDER BY id DESC",
            0,
            0,
        ),
        ("UPDATE accounts a SET a.limit=? WHERE a.order=?", 2, 1),
        (
            "UPDATE accounts a SET a.limit=? WHERE a.order=? ORDER BY a.id DESC LIMIT ?",
            3,
            1,
        ),
    ] {
        let plan = SqlRecognizerFactory::recognize(sql).unwrap();
        assert_eq!(plan.sql(), sql);
        assert_eq!(plan.parameter_count(), parameters);
        assert_eq!(plan.predicate_parameter_start(), predicate_start);
    }
}

#[test]
fn limit_binding_is_original_integer_and_bounded() {
    let plan = SqlRecognizerFactory::recognize(
        "UPDATE accounts SET balance=? WHERE id>? ORDER BY id LIMIT ?",
    )
    .unwrap();
    let selection = plan.dml_selection().unwrap();
    for (value, expected) in [
        (FieldValue::Signed(0), 0),
        (FieldValue::Unsigned(1024), 1024),
    ] {
        assert_eq!(
            selection
                .limit_value(&[FieldValue::Signed(8), FieldValue::Signed(1), value])
                .unwrap(),
            Some(expected)
        );
    }
    for value in [
        FieldValue::Signed(-1),
        FieldValue::Unsigned(1025),
        FieldValue::Unsigned(u64::MAX),
        FieldValue::Text("2".into()),
        FieldValue::Null,
    ] {
        assert!(selection
            .limit_value(&[FieldValue::Signed(8), FieldValue::Signed(1), value])
            .is_err());
    }
    assert!(selection.limit_value(&[]).is_err());
    assert_eq!(selection.suffix_sql(), "ORDER BY id LIMIT ?");
    assert!(!format!("{selection:?}").contains("accounts"));
}

#[test]
fn limited_order_covers_every_real_primary_key_without_adding_a_tie_breaker() {
    let columns = [("id", Some(1)), ("tenant", Some(2)), ("balance", None)]
        .into_iter()
        .enumerate()
        .map(|(i, (name, key))| {
            ColumnMeta::new(
                name.into(),
                ColumnType::SignedInteger,
                false,
                i as u32 + 1,
                key,
                None,
                None,
                None,
            )
            .unwrap()
        })
        .collect();
    let table = TableMeta::new("accounts".into(), columns).unwrap();
    for tail in [
        "ORDER BY balance DESC,tenant,id LIMIT 2",
        "ORDER BY ID,tenant DESC LIMIT ?",
        "ORDER BY balance",
    ] {
        SqlRecognizerFactory::recognize(&format!("DELETE FROM accounts {tail}"))
            .unwrap()
            .dml_selection()
            .unwrap()
            .validate_table(&table)
            .unwrap();
    }
    for tail in [
        "ORDER BY balance LIMIT 2",
        "ORDER BY id LIMIT 2",
        "ORDER BY tenant LIMIT 0",
        "ORDER BY missing,id,tenant LIMIT 1",
    ] {
        assert!(
            SqlRecognizerFactory::recognize(&format!("DELETE FROM accounts {tail}"))
                .unwrap()
                .dml_selection()
                .unwrap()
                .validate_table(&table)
                .is_err()
        );
    }
}

#[test]
fn unsafe_or_non_mysql_dml_tails_are_rejected() {
    for tail in [
        "LIMIT 1",
        "ORDER BY 1 LIMIT 1",
        "ORDER BY RAND() LIMIT 1",
        "ORDER BY CURRENT_TIMESTAMP,id LIMIT 1",
        "ORDER BY CURRENT_USER,id LIMIT 1",
        "ORDER BY id NULLS FIRST LIMIT 1",
        "ORDER BY id LIMIT 1 OFFSET 1",
        "ORDER BY id LIMIT 1,2",
        "ORDER BY id LIMIT ALL",
        "ORDER BY id LIMIT -1",
        "ORDER BY id LIMIT 1025",
        "ORDER BY id LIMIT '1'",
        "ORDER BY id LIMIT 1.0",
        "ORDER BY id,id LIMIT 1",
        "ORDER BY other.id LIMIT 1",
        "ORDER BY id LIMIT ? FOR UPDATE",
        "ORDER BY id LIMIT 1; DELETE FROM accounts",
        "ORDER BY id LIMIT 1 UNION SELECT 1",
    ] {
        for head in ["UPDATE accounts SET balance=1", "DELETE FROM accounts"] {
            assert!(
                SqlRecognizerFactory::recognize(&format!("{head} {tail}")).is_err(),
                "{head} {tail}"
            );
        }
    }
}
