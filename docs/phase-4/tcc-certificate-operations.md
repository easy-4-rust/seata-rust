# TCC 数据库服务器证书与信任根切换

配合[服务器证书联合验收](mysql-rm-host-tcc-certificates-contract.md)和[凭据轮换流程](tcc-credential-operations.md)。宿主仍通过应用显式绑定真实业务动作并调用 `MySqlRmHost::start_tcc`；配置或材料文件变化不会给既有进程隐式热更新。

```mermaid
flowchart LR
    A[预置 A+B 服务器信任] --> B[保持原客户端身份授权]
    B --> C[运维身份重载 B 服务器证书与匹配密钥]
    C --> D[新建连接观察实际 B 叶证书及物理实例]
    D --> E[新宿主读取 B-only 信任与新凭据]
    E --> F[独占原日志接管同一 Pending 分支]
    F --> G[确认所有消费者迁移后退役旧信任]
```

1. 核对实际数据库实例、SAN、根/叶证书、匹配私钥、有效期、账号与授权，并准备经过验证的回退材料。服务端私钥只交给数据库服务，不挂载到 Try 写入器、RM、TC 或观察器。TC/JDBC 接收服务器信任材料，业务进程只接收其所需的 CA、客户端证书及客户端私钥。
2. 在切换服务器前，让所有消费者具备接受新服务器链的配置。原 Java TC 的 JDBC 信任库可预置 A+B，Rust 应用通过原数据库 TLS 配置及受控重启读取新信任。已有池连接存活不能证明新信任生效；分别建立新连接验证账号、物理实例、数据库、TLS/cipher 与实际叶证书。
3. 当 MySQL 的 CA 上下文需要同时包含服务器新旧根时，检查它是否扩大客户端身份授权。本验收先给 Try 写入器和两个 RM 的账号设置原客户端证书的直接签发者约束，再重载 B；原 A 客户端保持授权，B 客户端实测拒绝。本 profile 的直接签发者 DN 不同；同 DN 换根、中间链和完整客户端根迁移需要另行验证。
4. 由独立运维身份操作，RM 不增加 TLS 重载或账号管理权限。以下仅示意已部署的服务器文件路径，证书与私钥必须匹配：

```sql
SET GLOBAL ssl_ca = '<ROOT_A_PLUS_B_PEM>';
SET GLOBAL ssl_cert = '<SERVER_B_CERTIFICATE_PEM>';
SET GLOBAL ssl_key = '<SERVER_B_PRIVATE_KEY_PEM>';
ALTER INSTANCE RELOAD TLS;
```

5. 使用默认失败回退语义，不启用 `NO ROLLBACK ON ERROR`。错误重载后核对新建连接仍使用原服务器身份，再修正材料。正确重载后分别验证 A-only 拒绝、B-only 和 A+B 接受；原固定 JDBC 驱动的新连接应观察到 B 的实际叶证书摘要。本次证据包含错误密钥的真实 3888 错误与上述新连接观测。
6. 按计划停止并替换原业务宿主，保留数据库、精确动作名、报告策略和独占原日志。恢复进程使用 B-only 信任及有效新口令，继续原 XID/branch，不重新执行 Try、Begin/Register/Report。TC 传输证书与数据库信任是两套独立材料；本轮 TC mTLS 的预批准 A/B 客户端接管策略保持。
7. 旧信任启动失败必须保持原 Pending 和业务状态。联试故意在 B 服务器上以有效新口令、旧 A-only 信任尝试启动，验证停在 `database_connect` 后再用正确材料恢复；生产正常流程应先完成信任分发，避免这个故障窗口。
8. 所有消费者完成迁移并验证新连接后，再按保留策略退役旧信任。重载不会撤销已有连接；需要退役既有会话时执行明确的连接生命周期操作。联试结束恢复 A 和原账号 X509 要求只是夹具复位，不能当作生产自动回滚策略。

依据：[MySQL 8.4 TLS 配置与重载](https://dev.mysql.com/doc/refman/8.4/en/using-encrypted-connections.html)。本轮不覆盖证书到期、吊销、客户端根迁移、复制传播、外部秘密管理、长期负载或完整生产门禁；TC 网络 mTLS 仍是测试侧车前端证据。
