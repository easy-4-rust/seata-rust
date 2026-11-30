//! TCC 宿主模式必须可显式建模，业务实现仍由程序化启动入口提供。
#![allow(clippy::unwrap_used)]
use seata_mysql_rm_host::HostTransactionMode;

#[test]
fn tcc_mode_is_an_explicit_host_resource_kind() {
    let mode = serde_json::from_str::<HostTransactionMode>("\"tcc\"");
    assert!(mode.is_ok(), "TCC host mode is not modeled");
    assert_ne!(mode.unwrap(), HostTransactionMode::At);
}
