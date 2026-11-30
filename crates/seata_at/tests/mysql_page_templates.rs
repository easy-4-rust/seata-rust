//! 原生分页模板的等价规范化必须保留词法、绑定与原只读边界。
#![allow(clippy::unwrap_used)]
use seata_at::{MySqlCountRecognizer, MySqlPageTemplate, MySqlSelectRecognizer};
use seata_datasource::FieldValue;

#[test]
fn count_one_is_normalized_only_in_the_explicit_template_plan() {
    let sql = "SELECT COUNT(1) FROM items WHERE id >= ?";
    assert!(MySqlCountRecognizer::recognize(sql).is_err());
    let plan = MySqlPageTemplate::recognize(sql, 0, 1, true).unwrap();
    assert!(plan.sql().contains("COUNT(*)"));
    assert!(!plan.sql().contains("1025"));
    assert_eq!(
        plan.bind(vec![FieldValue::Unsigned(5)]).unwrap(),
        [FieldValue::Unsigned(5)]
    );
}
#[test]
fn comma_parameters_preserve_mysql_offset_then_count_semantics() {
    let sql = "SELECT id FROM items WHERE id >= ? ORDER BY id LIMIT ?,?";
    assert!(MySqlSelectRecognizer::recognize(sql).is_err());
    let plan = MySqlPageTemplate::recognize(sql, 2, 1, false).unwrap();
    assert_eq!(plan.parameter_count(), 3);
    assert!(plan.sql().contains("LIMIT ? OFFSET ?"));
    assert_eq!(
        plan.bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048),
            FieldValue::Unsigned(1)
        ])
        .unwrap(),
        [
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048)
        ]
    );
}
#[test]
fn counting_drops_only_ast_clauses_and_preserves_literal_keywords() {
    let plan=MySqlPageTemplate::recognize("SELECT id FROM items WHERE note=' keep limit ?,? order by ? from x' AND id >= ? ORDER BY id LIMIT ?,?",2,1,true).unwrap();
    assert!(plan.sql().contains("' keep limit ?,? order by ? from x'"));
    assert_eq!(plan.parameter_count(), 3);
    assert_eq!(
        plan.bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048),
            FieldValue::Unsigned(1)
        ])
        .unwrap(),
        [FieldValue::Unsigned(1)]
    );
    assert!(plan
        .bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048),
            FieldValue::Unsigned(1025)
        ])
        .is_err());
}
#[test]
fn mixed_literal_and_bound_comma_arguments_are_not_swapped() {
    for (sql, values) in [
        (
            "SELECT id FROM items WHERE id>=? LIMIT 8,?",
            vec![FieldValue::Unsigned(1), FieldValue::Unsigned(1)],
        ),
        (
            "SELECT id FROM items WHERE id>=? LIMIT ?,1",
            vec![FieldValue::Unsigned(1), FieldValue::Unsigned(2048)],
        ),
    ] {
        let plan = MySqlPageTemplate::recognize(sql, 0, 1, false).unwrap();
        assert_eq!(plan.bind(values.clone()).unwrap(), values);
    }
}
#[test]
fn default_pagination_is_bounded_and_does_not_interpolate_bindings() {
    let plan =
        MySqlPageTemplate::recognize("SELECT id FROM items WHERE note=? ORDER BY id", 2, 1, false)
            .unwrap();
    assert!(plan.sql().contains("LIMIT 1 OFFSET 2"));
    let value = FieldValue::Text("secret order by ? limit 1,2".into());
    assert_eq!(plan.bind(vec![value.clone()]).unwrap(), [value]);
    assert!(!plan.sql().contains("secret"));
    for (offset, size) in [(1_000_001, 1), (0, 0), (0, 1025)] {
        assert!(MySqlPageTemplate::recognize("SELECT id FROM items", offset, size, false).is_err());
    }
}
#[test]
fn unsafe_template_shapes_and_parser_token_loss_are_still_rejected() {
    for sql in [
        "SELECT COUNT(id) FROM items",
        "SELECT COUNT(NULL) FROM items",
        "SELECT COUNT(1.0) FROM items",
        "SELECT COUNT(+1) FROM items",
        "SELECT COUNT(?) FROM items",
        "SELECT COUNT(DISTINCT 1) FROM items",
        "SELECT schema_name.COUNT(1) FROM items",
        "SELECT `COUNT`(1) FROM items",
        "SELECT id FROM items FOR UPDATE",
        "SELECT id FROM items; DELETE FROM items",
        "SELECT SLEEP(1) FROM items",
        "SELECT ALL id FROM items LIMIT 1,2",
        "SELECT id FROM items LIMIT 1,2 OFFSET 3",
        "SELECT id FROM items /* comment */ LIMIT 1,2",
    ] {
        assert!(
            MySqlPageTemplate::recognize(sql, 0, 1, true).is_err(),
            "{sql}"
        );
    }
    assert!(MySqlPageTemplate::recognize("SELECT COUNT(1) FROM items", 0, 1, false).is_err());
}
#[test]
fn derived_count_keeps_its_inner_pagination_and_exact_arity() {
    let plan = MySqlPageTemplate::recognize(
        "SELECT COUNT(1) FROM (SELECT id FROM items WHERE id>=? LIMIT ? OFFSET ?) AS page_rows",
        0,
        1,
        true,
    )
    .unwrap();
    assert!(plan.sql().contains("LIMIT ? OFFSET ?"));
    assert_eq!(
        plan.bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(5),
            FieldValue::Unsigned(2)
        ])
        .unwrap(),
        [
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(5),
            FieldValue::Unsigned(2)
        ]
    );
    assert!(plan.bind(vec![]).is_err());
}

#[test]
fn derived_comma_count_preserves_inner_window_and_mysql_binding_order() {
    let sql="SELECT COUNT(1) FROM (SELECT id FROM items WHERE id>=? ORDER BY id LIMIT ?,?) AS page_rows";
    assert!(MySqlCountRecognizer::recognize("SELECT COUNT(*) FROM (SELECT id FROM items WHERE id>=? ORDER BY id LIMIT ?,?) AS page_rows").is_err());
    let plan = MySqlPageTemplate::recognize(sql, 2, 1, true).unwrap();
    assert!(plan.sql().contains("LIMIT ? OFFSET ?"));
    assert_eq!(
        plan.bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048),
            FieldValue::Unsigned(1)
        ])
        .unwrap(),
        [
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048)
        ]
    );
    assert!(plan
        .bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2048),
            FieldValue::Unsigned(1025)
        ])
        .is_err());
}

#[test]
fn derived_comma_fidelity_does_not_rewrite_literal_parentheses_or_expand_shapes() {
    let plan=MySqlPageTemplate::recognize("SELECT COUNT(1) FROM (SELECT id FROM items WHERE note='literal limit ?,?) from x' AND id>=? ORDER BY id LIMIT ?,?) AS page_rows",2,1,true).unwrap();
    assert!(plan.sql().contains("'literal limit ?,?) from x'"));
    assert_eq!(
        plan.bind(vec![
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2),
            FieldValue::Unsigned(1)
        ])
        .unwrap(),
        [
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(1),
            FieldValue::Unsigned(2)
        ]
    );
    for sql in ["SELECT COUNT(1) FROM (SELECT id FROM items LIMIT ?,?) AS page_rows WHERE id>0","SELECT COUNT(1) FROM (SELECT id FROM (SELECT id FROM items LIMIT ?,?) AS inner_rows) AS page_rows","SELECT COUNT(note) FROM (SELECT note FROM items LIMIT ?,?) AS page_rows","SELECT COUNT(1) FROM (SELECT ALL id FROM items LIMIT ?,?) AS page_rows"] {
        assert!(MySqlPageTemplate::recognize(sql,0,1,true).is_err(),"{sql}");
    }
}
