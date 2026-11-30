# XA 数据库服务器证书、共享 CA 与原 Pending 接管

对应 [服务器证书切换契约](../../mysql-rm-host-xa-certificates-contract.md)、V1 WP07 和既有 XA TLS/权限/凭据契约。合格现场为 [20261130_211111_5728ddbf](20261130_211111_5728ddbf/result.json)，操作顺序见 [宿主证书指南](../../../../examples/mysql_rm_host/README_XA_CERTIFICATES.md)。这是固定 MySQL profile 的 V5_HOST 证据，完整生产门禁保持开放。

## 已验证行为

双 GNU Rust 1.99/1.85、原 Java TC、数据库 TLS 和 TC mTLS 共八笔事务完成，包含提交/回滚四次原 Pending 强杀后切换服务器根的接管。A/B 使用不同根、不同服务器密钥及相同 IP SAN。原 TC JDBC 信任库提前导入 A+B，宿主替代实例使用 B-only 验证，原资源/数据库 UUID/分支和日志保持。

四次错误证书/私钥配对重载均真实返回 3888；随后新连接仍接受 A、拒绝 B，验证默认失败回滚保持旧 TLS。正确切换 B 时必须在 MySQL 的共享 CA 上下文加入 B，否则服务器链校验失败。共享 CA 为 A+B 前，运行账号固定原客户端证书的实际 issuer，MySQL 显示 SPECIFIED 并记录原 issuer。四次新根 B 客户端证书使用有效口令仍以 1045 拒绝，原 A 客户端证书正常连接。

共 32 次独立新建 CLI 连接验证错误重载、切换和恢复阶段，16 次拒绝包含十二次 2026 服务器信任拒绝及四次 1045 客户端 issuer 拒绝。八个独立 JRE 进程使用与原 TC 相同、未修改的 JDBC JAR：A-only 信任四次在 TLS 阶段失败；A+B 四次成功，并直接从该 JDBC 连接的实际 SSLSocket 读取服务器 B 叶证书 SHA-256、TLSv1.3、cipher、同一 UUID/数据库及驱动版本。

四个旧 A-only 配置的正常宿主使用有效新密码，在 database_connect 阶段拒绝，没有新增 TC 连接或改写 Pending；原控制行保持 phase=0/completed=0，业务未可见、原 Prepared 保留。B-only 替代宿主重开原日志后，既有 phase 撤权 503/200、TC 失败回调及同 PID 恢复检查继续通过，最终由原 TC 完成原分支。结束恢复服务器 A、原账号 X509 要求及测试凭据，正常授权前后保持一致。

此前 [210220 失败现场](20261130_210220_952b4a1e/run-failure.json) 在尝试 A-only CA 下加载 B 服务器证书时报 3888 Invalid certificates。现场保留，未改写为成功，计入合格事务为零。更正共享 CA 重叠并增加客户端 issuer 限制后重新完整运行。失败现场的原 catalog 在 proxy-cleanup-failure.json 生成前写出，补充清理报告记录其未覆盖成员摘要；该覆盖缺口不会转为合格证据。

## 复验及边界

```powershell
python -B tools/formal-source-junit/validate_linux_xa_certificates.py docs/phase-4/evidence/xa-linux-certificates/20261130_211111_5728ddbf
python -B tools/formal-source-junit/validate_xa_grant_probe_queries.py docs/phase-4/evidence/xa-linux-certificates/20261130_211111_5728ddbf
```

源码和运行前摘要、原帧/数据库/进程/JDBC 原输出都在合格现场。补充验证记录保存二进制复用、清理和语义削弱报告；补充文件不冒充运行前冻结输入。

生产 Rust 和依赖未改：十二个 GNU ELF 与 bb433a4c5 所用字节相同，1,373 个 Rust/Cargo 输入摘要相同；本轮重新执行现场，JDBC 观察器另行以 UTF-8/Java 8 目标编译，并在固定 JRE 中实际运行。完整工作区、Windows 事务、本机 Rust 单元/Clippy 本轮未重跑。

本 profile 验证 A/B 不同 issuer DN 的直接签发者，ISSUER 是名称约束，不能据此推断同名 CA、全部中间链或证书指纹授权兼容。到期/吊销、客户端认证根整体迁移、生产 TLS 网关、复制传播、长期负载、原 TC 数据库故障和完整 WP05/WP07/Phase4、Phase5–7 继续验收。原 Java TC JAR 未改，TC mTLS 仍由受控测试终止侧车提供，默认 AT 和实验性提交门禁保持。

23 项新增证书/JDBC/issuer 语义削弱和既有 125 项削弱全部拒绝，正向现场修改前后通过；另执行十项全计划审计及十四项维护帧测试。报告见 [补充验证记录](verification-20261130/catalog.json)，机器汇总见 [certificates.json](../../mysql-rm-host-xa-certificates.json)。

失败现场 25 个、合格现场 72 个，共 97 个自有容器按 owner/image 校验后移除，docker ps -a 各 owner 复查为零。合格 catalog 成员及字节完整；失败 catalog 的一个后生成诊断成员由补充报告单独记录，原 catalog 未重写。
