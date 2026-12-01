/// 显式选择的注册证明，不允许从消息内容自动推断或降级认证方式。
/// 对应 Java: AuthValidator 的身份准入职责；叶证书绑定为 Rust 策略扩展。
#[derive(Clone)]
pub(super) enum TcCredentialAuth {
    SharedSecret(String),
    PeerCertificate([u8; 32]),
}
