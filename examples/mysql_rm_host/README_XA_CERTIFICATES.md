# XA 数据库服务器证书和信任根切换

本流程切换数据库服务器身份以及客户端验证服务器所用的信任根。客户端证书的授权是另一项策略。MySQL 的 CA 上下文也参与服务器证书链验证；重叠期 CA 文件包含 A+B 前，先固定运行账号已批准的客户端颁发者，不能把新增服务器根自动当作新增客户端授权。

1. 核对服务器证书 SAN 与实际数据库地址、有效期、用途、证书链及对应私钥。提前将新服务器根 B 加入需要保持连接能力的客户端信任配置；保留旧根 A 作为重叠期。原 TC JDBC 信任库也要预置新根。通过实际新建连接验证配置，不以原连接存活代替新信任生效。
2. 保持原数据库 UUID、协议表、资源 URL、XA 模式和日志归属。发布宿主信任配置须按部署方式重新启动；运行中的宿主不会因 CA 文件改变而自动热更新。使用独占原日志，旧拥有者结束并释放租约后才启动替代实例。
3. 运维身份先按实际客户端证书的 issuer DN 配置账号约束，再设置 A+B CA 文件、新服务器证书和匹配私钥。示例中的 issuer 必须精确匹配证书中的颁发者（包括顺序和大小写）；存在中间 CA 时不能用根 subject 冒充叶证书 issuer：

   ```sql
   ALTER USER 'rm_next'@'application_host'
     REQUIRE ISSUER '<exact-approved-client-issuer-DN>';
   ```

   然后执行 `ALTER INSTANCE RELOAD TLS`。使用默认失败回滚语义，保留失败原因为诊断；不要使用 `NO ROLLBACK ON ERROR`。失败时先验证原 TLS 上下文仍可建立新连接，再修复配置。
4. 切换成功后，分别用 A-only、B-only 和 A+B 建立新连接：B-only/A+B 应成功，已不信任新服务器的 A-only 应失败。客户端保持 verifyIdentity、原 IP/DNS 身份和 X509 认证。对原 JDBC 驱动另开新连接，核对实际服务器证书摘要、TLS/cipher 和物理数据库身份。
5. 替代宿主可配置 B-only 信任，使用有效部署口令和原日志启动，检查启动及 readiness。原 TC 继续原分支回调或重试；不重新 Begin、不重放业务、不手改 Pending。确认分支、业务及原生日志最终一致后，再按消费者清单收敛旧服务器根的信任。
6. 回退服务器身份同样需要客户端仍信任回退的根。B-only 客户端不能假定自动接受 A；先完成受控信任配置和独占日志接管，再验证回退的新建连接。不要在共享 CA 重叠期无条件移除客户端 issuer 约束。服务器重载不终止既有 TLS 会话；连接排空按既有部署流程执行。

示例配置只调整已存在的数据库 CA 字段，其他 TLS 身份及数据库参数沿用有效配置：

```json
{
  "mode": "verify_identity",
  "ca_pem": "/run/secrets/mysql-server-root-b.pem",
  "client_certificate_pem": "/run/secrets/mysql-client.pem",
  "client_private_key_pem": "/run/secrets/mysql-client.key.pem"
}
```

这是 `database.tls` 片段，文件名须替换为部署的受控凭据路径。新服务器根的分发不等于变更 MySQL 对客户端证书的信任；两项策略应分别验收，并用新根签发但未获客户端授权的证书验证连接仍被拒绝。

对应 [服务器证书切换契约](../../docs/phase-4/mysql-rm-host-xa-certificates-contract.md)。自动夹具在原 Pending 上包含错误密钥重载失败、旧信任宿主拒绝及新信任接管；测试故障强杀不代替日常正常停机。证书到期/吊销、客户端认证根迁移、复制传播、长时负载和完整生产门禁继续验收。issuer 要求见 [MySQL 账号 TLS 约束](https://dev.mysql.com/doc/refman/8.4/en/create-user.html)。重载语义见 [MySQL 官方文档](https://dev.mysql.com/doc/refman/8.4/en/using-encrypted-connections.html)。
