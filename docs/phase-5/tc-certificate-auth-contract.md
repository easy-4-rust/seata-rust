# Phase 5：显式客户端证书注册授权

为后续原版 Java/Go SDK 互操作补充注册授权模式。固定 Java 2.5.0 的 TmNettyRemotingClient#getExtraData、RegisterTMRequest 及 RmNettyRemotingClient#getPoolKeyFunction 表明默认元数据不能当作既有 Rust 原始秘密字段比较。本增量不宣称 Java V4 签名算法或完整 SDK 联试已完成。

1. 现有 TcCredential::new 和旧 JSON 配置继续使用共享秘密模式，校验语义不变。新增显式 peer_certificate 模式；只信任同一物理 mTLS 握手已验证的客户端叶证书 SHA-256，不从原生消息、配置外部头或转发字段获取指纹。
2. 证书模式逐项绑定原应用、组、角色、稳定实例和精确资源；仅受信 CA、其他叶证书、错误应用/组/角色/资源或明文连接均不能登记。正常重连须重新握手并匹配原指纹。无自动降级、证书通配或匿名模式。
3. 注册 extraData 在证书模式只是有界、不授予权限的原 SDK 元数据，可以为空；签名文本不作 Java V4 签名验收。证书持有者只能使用显式配置的应用/组/角色，不能由帧扩权。共享秘密模式不接受证书替代其秘密。
4. API 明确选择证书构造器。JSON 只有 auth_mode=peer_certificate 且提供 64 位十六进制 peer_certificate_sha256、没有 secret_file 时准入；旧模式仍要求 secret_file，混合或缺失输入拒绝。全零指纹拒绝，Debug/错误不输出材料。
5. 双 Rust 1.99/1.85 实际 MySQL/mTLS 验证另一有效受信叶证书拒绝、明文拒绝、错误身份/角色拒绝，随后原正式 TM/RM 无秘密元数据登记、提交/回滚及原身份回调；验证拒绝后的零业务副作用和原共享秘密回归。
6. 本模式是 Rust TC 的明确授权策略，并非 Java 默认认证插件。证书签发/续期/撤销、动态配置、多实例密钥轮换、Java/Go SDK 完整网络互操作及 Phase 6–7 继续保持门禁。
