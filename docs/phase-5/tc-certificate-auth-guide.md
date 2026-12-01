# TC 显式证书注册模式

该模式解决原版客户端注册元数据与原始共享秘密字段的差异，依据[授权契约](tc-certificate-auth-contract.md)。它是 Rust TC 的明确授权策略，不实现 Java 默认 V4 签名检查；完整 Java/Go SDK 网络联试尚未完成。

默认仍为 shared_secret：旧 TcCredential::new、原 secret_file JSON 配置和原秘密校验保持兼容。选择 peer_certificate 时，TC 从同一已验证的 TLS 1.3 连接取客户端叶证书 DER，计算 SHA-256，再按显式应用、组、角色、稳定实例和资源授权。消息 extraData 只保留为有界元数据，不提供身份权限。明文连接没有握手指纹，不能使用证书模式。

在 credentials 项中显式选择，例如以下模板中的指纹必须替换为真实客户端叶证书的 64 位十六进制 SHA-256：

```json
{
  "application_id": "order-rm",
  "group": "order-group",
  "client_id": "order-rm-01",
  "role": "rm",
  "auth_mode": "peer_certificate",
  "peer_certificate_sha256": "<替换为客户端叶证书 DER 的 64 位十六进制 SHA-256>",
  "resources": [{"branch_type": "at", "resource_id": "mysql://orders"}]
}
```

证书模式必须移除 secret_file；混合字段、缺少显式模式、未知模式、错误长度/字符或全零指纹均拒绝。共享秘密模式仍必须有 secret_file，不能凭正确证书跳过秘密。mTLS 的 CA 验证与原 TLS 配置均继续执行；仅受信 CA 或另一张有效叶证书不能代替指定叶证书。请核对客户端叶证书，不能填写服务端证书、CA 或 PEM 文件文本的摘要。

同一证书如果被显式配置到多个应用/角色，将具有这些配置项的授权组合；同一物理连接的已登记身份仍不可变。配置不自动推导实例身份或授权资源，不提供证书通配符。当前单个稳定实例只有一个配置项，证书续期/撤销、双证书切换与动态刷新尚未联合验收。

Rust 调用方使用 TcCredential::for_certificate 并传入原应用/组/实例/角色、32 字节 SHA-256 和精确资源。它可以在 API 层构造，但只有实际 mTLS 连接才有证书证明；放入明文服务不会获得身份。错误和 Debug 不输出证明材料。

完成配置后沿用 check/run 流程，不重建数据库、不修改原会话、Undo 或编号域。现有库的升级、原实例接管和生产运维仍按各自契约审计，不能据此自动切换已有工作负载。

传输协商、合并帧和聚合资源注册仍须在实际 SDK 网络联试中验证或补齐；当前每个注册帧使用一个精确资源，不能据证书模式通过宣称原版 Java/Go 客户端已全面兼容。
