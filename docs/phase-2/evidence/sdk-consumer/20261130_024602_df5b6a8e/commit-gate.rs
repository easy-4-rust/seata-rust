#[allow(dead_code)]
fn check(value: seata_db_mysql::MySqlCommitCheckedTransaction, observer: &seata_db_mysql::MySqlDataSourceManager) {
    std::mem::drop(value.commit_changed(observer));
}
fn main() {}
