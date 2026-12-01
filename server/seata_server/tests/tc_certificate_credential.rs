//! 证书身份必须显式选择，不能通过空秘密或默认指纹启用。
#![allow(clippy::unwrap_used)]
use seata_server::{TcCredential, TcRole};
#[test]
fn certificate_identity_requires_nonzero_explicit_pin_and_stays_redacted() {
    assert!(TcCredential::for_certificate(
        "app".into(),
        "group".into(),
        "instance".into(),
        TcRole::Tm,
        [0; 32],
        Vec::new()
    )
    .is_err());
    let credential = TcCredential::for_certificate(
        "app".into(),
        "group".into(),
        "instance".into(),
        TcRole::Tm,
        [1; 32],
        Vec::new(),
    )
    .unwrap();
    let debug = format!("{credential:?}");
    assert!(!debug.contains("instance") && !debug.contains("010101"));
}
