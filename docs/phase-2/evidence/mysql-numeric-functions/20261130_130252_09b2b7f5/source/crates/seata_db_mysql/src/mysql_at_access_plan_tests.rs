//! 清单边界、内部表隔离和调试脱敏。
#![allow(clippy::unwrap_used)]
use super::MySqlAtAccessPlan;

#[test]
fn bounded_manifest_keeps_order_and_hides_identifiers() {
    let plan = MySqlAtAccessPlan::new(vec!["secret_orders".into(), "order_items".into()]).unwrap();
    assert_eq!(plan.tables(), &["secret_orders", "order_items"]);
    assert!(!format!("{plan:?}").contains("secret_orders"));
    assert!(MySqlAtAccessPlan::new((0..64).map(|n| format!("table_{n}")).collect()).is_ok());
    assert!(MySqlAtAccessPlan::new((0..65).map(|n| format!("table_{n}")).collect()).is_err());
}
#[test]
fn invalid_identifiers_internal_tables_and_duplicates_are_rejected() {
    assert!(MySqlAtAccessPlan::new(vec![]).is_err());
    for name in [
        "undo_log",
        "UNDO_LOG",
        "seata_rs_at_branch_v1",
        "seata_rs_at_resource_binding",
        "Seata_Rs_other",
        "db.orders",
        "`orders`",
        "x;DELETE",
        "1orders",
        "",
        " ",
    ] {
        assert!(MySqlAtAccessPlan::new(vec![name.into()]).is_err());
    }
    assert!(MySqlAtAccessPlan::new(vec!["orders".into(), "ORDERS".into()]).is_err());
}
