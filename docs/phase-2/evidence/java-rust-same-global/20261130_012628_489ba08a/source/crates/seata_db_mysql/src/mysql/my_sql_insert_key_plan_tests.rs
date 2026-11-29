//! 生成键计划区分原回执与批量实际发现；零/NULL 和原模式在业务执行前分类。
#![allow(clippy::unwrap_used)]
use super::my_sql_insert_key_plan::MySqlInsertKeyPlan;
use crate::MySqlStatementResult;
use seata_datasource::{ColumnDomain, ColumnMeta, ColumnType, FieldValue, TableMeta};
fn table(unsigned: bool, bits: u8) -> TableMeta {
    TableMeta::new(
        "items".into(),
        vec![ColumnMeta::new(
            "id".into(),
            if unsigned {
                ColumnType::UnsignedInteger
            } else {
                ColumnType::SignedInteger
            },
            false,
            1,
            Some(1),
            None,
            None,
            None,
        )
        .unwrap()
        .with_domain(ColumnDomain::Integer { bits, unsigned })
        .unwrap()
        .with_auto_increment(true)
        .unwrap()],
    )
    .unwrap()
}
#[test]
fn zero_mode_and_null_control_generation_without_inventing_batch_ids() {
    let zero = vec![vec![FieldValue::Unsigned(0)]];
    assert!(matches!(
        MySqlInsertKeyPlan::assigned(zero.clone(), true, false).unwrap(),
        MySqlInsertKeyPlan::Generated
    ));
    assert!(matches!(
        MySqlInsertKeyPlan::assigned(zero, true, true).unwrap(),
        MySqlInsertKeyPlan::Explicit(_)
    ));
    assert!(matches!(
        MySqlInsertKeyPlan::assigned(vec![vec![FieldValue::Null]], true, true).unwrap(),
        MySqlInsertKeyPlan::Generated
    ));
    assert!(matches!(
        MySqlInsertKeyPlan::assigned(
            vec![vec![FieldValue::Null], vec![FieldValue::Unsigned(200)]],
            true,
            false
        )
        .unwrap(),
        MySqlInsertKeyPlan::GeneratedBatch { rows: 2, .. }
    ));
    assert!(matches!(
        MySqlInsertKeyPlan::generated(2).unwrap(),
        MySqlInsertKeyPlan::GeneratedBatch { rows: 2, .. }
    ));
}

#[test]
fn generated_batches_bound_rows_and_keep_explicit_zero_or_low_keys() {
    assert!(MySqlInsertKeyPlan::generated(0).is_err());
    assert!(MySqlInsertKeyPlan::generated(1025).is_err());
    assert!(matches!(
        MySqlInsertKeyPlan::generated(1024).unwrap(),
        MySqlInsertKeyPlan::GeneratedBatch { rows: 1024, .. }
    ));
    let keys = vec![vec![FieldValue::Signed(0)], vec![FieldValue::Null]];
    match MySqlInsertKeyPlan::assigned(keys.clone(), true, true).unwrap() {
        MySqlInsertKeyPlan::GeneratedBatch { rows, explicit } => {
            assert_eq!(rows, 2);
            assert_eq!(explicit, vec![vec![FieldValue::Signed(0)]]);
        }
        _ => panic!("generated batch expected"),
    }
    match MySqlInsertKeyPlan::assigned(keys, true, false).unwrap() {
        MySqlInsertKeyPlan::GeneratedBatch { rows, explicit } => {
            assert_eq!(rows, 2);
            assert!(explicit.is_empty());
        }
        _ => panic!("generated batch expected"),
    }
    assert!(MySqlInsertKeyPlan::generated(2)
        .unwrap()
        .resolve(MySqlStatementResult::new(2, 100), &table(true, 64))
        .is_err());
}
#[test]
fn original_unsigned_id_is_lossless_and_count_zero_and_domain_overflow_are_rejected() {
    let id = 9223372036854775811;
    assert_eq!(
        MySqlInsertKeyPlan::Generated
            .resolve(MySqlStatementResult::new(1, id), &table(true, 64))
            .unwrap(),
        vec![vec![FieldValue::Unsigned(id)]]
    );
    assert!(MySqlInsertKeyPlan::Generated
        .resolve(MySqlStatementResult::new(1, id), &table(false, 64))
        .is_err());
    assert!(MySqlInsertKeyPlan::Generated
        .resolve(MySqlStatementResult::new(1, 256), &table(true, 8))
        .is_err());
    assert!(MySqlInsertKeyPlan::Generated
        .resolve(MySqlStatementResult::new(1, 0), &table(true, 64))
        .is_err());
    assert!(MySqlInsertKeyPlan::Generated
        .resolve(MySqlStatementResult::new(2, 100), &table(true, 64))
        .is_err());
}
