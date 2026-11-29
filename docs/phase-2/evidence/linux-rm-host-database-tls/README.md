# Linux 正常宿主恢复：MySQL TLS 组合

当前工具在增加 Linux TC mTLS 后，已[重新完成数据库 TLS 独立组合两笔](20261130_044253_13ee1c89/result.json)，[独立核验](20261130_044253_13ee1c89/audit/independent-validation.json)通过；catalog 为 `aa8c022bb96d20ddb00c2365e1191374bb087e5dbec7d49a0f15f4721cc4d2c7`。以下保留原阶段现场；匹配当前工具源码的复核使用此次回归包。[TC mTLS 与数据库 TLS 组合](../linux-tc-mtls/README.md)另有证据。

对应 [WP07 增量契约](../../linux-rm-host-database-tls-contract.md)。本轮只扩展运行器、核验器和证据，生产 Rust、迁移、依赖锁与默认实验提交门槛均未改。

最终 TLS 现场：[20261130_042218_72daa5e0](20261130_042218_72daa5e0/result.json)。Rust 1.99 GNU ELF 的正常 RM 宿主、原 rbatis 生产者、原 Java TC 与 MySQL 均实际运行于 Linux。MySQL 强制 secure_transport/TLS 1.3；两代宿主分别使用 REQUIRE X509 的 `host_tls_one`、`host_tls_two`，校验 CA 和真实 127.0.0.1 身份。原 TC 使用 VERIFY_IDENTITY 与 D 盘运行目录中的信任库，生产者及其观察连接启用已有 CA 验证配置。控制器、透明帧记录器和原 Java Undo parser 运行于 Windows。

## 实际结果

| TLS 原 TC 方向 | 改写 Undo 的原回调失败 | 原字节恢复后的成功 | 强杀 / 干净关闭 |
|---|---:|---:|---|
| commit | 5 | 1 | SIGKILL 137 / SIGTERM 0 |
| rollback | 1 | 1 | SIGKILL 137 / SIGTERM 0 |

每笔事务原 Begin、BranchRegister、成功报告及全局结束请求各一次。第一正常功能宿主持久 Pending 后强杀；第二宿主重开同一日志，拒绝合法改写的 Undo，恢复原字节后保持同一 PID、XID/branch/resource 完成原 TC 重试与持久 Completed。原 TC Global/Branch/Lock 与 Normal Undo 均收敛；真实 SIGTERM 清理、监听关闭及原 Java parser 两份 Undo 语义重编码通过。

独立 MySQL DEFINER 观察过程从实际宿主会话记录 CONNECTION_ID、账号、Ssl_version 和 Ssl_cipher：两账号最终累计分别采样 9、63 个连接，全部为 TLSv1.3 且 cipher 非空。回滚方向须有新的连接 ID，不能使用提交方向历史行充数。强杀并释放原屏障后、第二宿主干净关闭后，独立 performance_schema 查询均确认对应账号没有残留连接。cipher 采样覆盖两代宿主账号；生产者与原 TC 的校验配置和服务端强制策略另行记录。

五种错误配置实际执行同一正常功能 Linux ELF：错误根、错误 SAN、缺失客户端证书、无关客户端证书、错误口令。均退出 1、固定错误阶段 database_connect、无 started 事件、无 TC 陷阱连接且清理标志正常。错误 SAN 场景实际重载 MySQL 服务证书后再恢复。公开证书进入证据；私钥和信任库保留 D 盘。最终 TLS 的八个主流程容器及五个拒绝场景容器均清理。

同版工具的[普通路径回归](../linux-rm-host-recovery/20261130_042218_d5334265/result.json)也完成原 TC 提交/回滚两笔，独立核验通过。本轮正式结果共四笔全局事务；没有重复宣称新的双 Rust 全工作区回归数量。

## 核验与复现

[独立核验](20261130_042218_72daa5e0/audit/independent-validation.json)确认正常宿主构建图未启用实验提交、真实 Linux JVM/进程/挂载、原 TC/驱动字节、原始协议帧、数据库与日志前缀、TLS 策略、实际会话、五种拒绝及私有材料边界。七项重算 catalog 的证据反例被拒绝：错误 TLS 版本、空 cipher、联系 TC、宿主改成不验证、JDBC 缺身份验证、仅保留历史连接、错误拒绝阶段。

TLS catalog SHA-256：`af7ba495240ccfab762e9146f225330ba76db8191a26426d72b844b8e8faed2b`。普通回归 catalog：`8a43700c6c8b965516862d167ba03bc3fb9946dac236a4a3f580a6cf6c13fb07`。

沿用现有 GNU 目标、Zig 和不可变 Ubuntu/MySQL/JRE 镜像，不安装工具或拉取镜像。Windows 子进程 TEMP/TMP 固定为 D 盘。使用封存 `audit/linux-build.ps1` 的双构建 Cargo 输出：

```powershell
python -B tools/formal-source-junit/linux_rm_host_recovery.py --database-tls --build-json <双构建.jsonl> --build-log <构建.log>
python -B tools/formal-source-junit/validate_linux_rm_host_database_tls.py docs/phase-2/evidence/linux-rm-host-database-tls/20261130_042218_72daa5e0
```

[首次采样失败](20261130_041538_9029539b/commit-one-mysql-closed.stdout)保留强杀时仍在等待原屏障的服务端查询，未计入通过；其原 helper 快照按运行时冻结 SHA 精确恢复并标注来源。最终改为先释放原屏障，再有界核验连接消失，不把客户端死亡等同于服务端查询立即结束。[中间通过包](20261130_041718_ad049ff8/result.json)仅保留历史；固定 D 盘临时目录后已重新执行最终 TLS 与普通矩阵。

账号使用夹具授权（admission.* 与 PROCESS）；Linux 最小权限组合仍待验收。Rust 1.85 Linux、TC mTLS Linux 组合、证书轮换、独立主机/systemd、多发行版、长负载及完整 WP07/Phase 5–7 继续开放。
