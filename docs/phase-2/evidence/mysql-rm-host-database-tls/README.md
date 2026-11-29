# RM host 数据库 TLS 与 Undo 恢复现场

[正式契约](../../../phase-1/mysql-rm-host-database-tls-contract.md)；[通过包](20261129_213235_6884a9d4/result.json)。

双 Rust 1.99/1.85、提交与补偿四笔真实原 Java TC 全局事务通过。原 rbatis 业务与 Java 格式 Undo/SHA 原子提交，第一宿主真实 Pending 后被杀，第二宿主使用独立 X509 数据库账号接管同一日志并拒绝空格改写 Undo；恢复原字节后保持 PID 和分支不变继续完成，重开日志为 Completed。原 Java parser、真实 TC 登记/结束/回调帧、锁、业务、原摘要和终态独立核验。

自有 MySQL 强制 secure transport、只启用 TLS 1.3，宿主账号 REQUIRE X509，宿主校验真实 IP SAN/指定 CA 并提供客户端身份。原 Java TC JDBC 同样开启 VERIFY_IDENTITY 和专属可信证书库。双版本各五种正常宿主进程拒绝（错误根、同根错误服务器 SAN、缺少客户端证书、无关客户端证书、错误口令），全部在 database_connect 阶段退出，无 started、RM 日志或 TC 连接。错误 SAN 使用实际 MySQL TLS 通道重载，随后恢复正确服务器证书。

实际连接的 TLS 版本和 cipher 由自有库 init_connect 观察过程读取 performance_schema.session_status，按 CONNECTION_ID 和 USER() 持久记录，再由独立 SQL 取证。每场景清除旧记录，两个账号只分别供两个宿主使用；进程死亡/停止后另查 threads 确认会话归零。该过程只是联试观测工具，不属于产品迁移，也没有改变连接池的关闭策略或业务事务语义。

[首轮失败](20261129_212919_8c876302/observation-failure.json)保留：误将宿主 started 视为空闲连接仍存在，实际池会关闭已用连接，故会话快照为空而中断；没有将此轮列为通过，也没有通过强留连接或改产品行为掩盖问题。诊断时重新启动的自有数据库已停止。

双版本全工作区各 904 passed / 425 ignored；client、正常 host、TLS 夹具及明文生产者严格 Clippy 通过，正常 host 依赖图不含 experimental_changed_commit，格式检查通过。新增忽略项仅是 D 盘证书导出工具，不代表新增未运行的业务验收；原导出工具在本包实际执行。只有生产者显式启用实验业务提交。

复验：`python -B tools/formal-source-junit/validate_rm_host_recovery.py --evidence <通过包>`；重跑：`native_rm_host_recovery.py --database-tls`；双版本回归：`rm_host_recovery_regression.py --evidence <通过包>`。历史包需对应提交源码；私钥和信任库仅在 D 盘夹具，Git 只保存公开证书。

本轮验证数据库 TLS 组合恢复，TC 传输沿用原路径，不将独立历史 TC mTLS 现场冒充本轮新执行。生产最小权限、证书吊销/到期、Linux、长期负载、完整 SQL/写入器、WP05/WP07 与 Phase 5–7 仍开放。


[数据库健康门禁后的当前源码回归](20261129_214723_d76b6ef4/result.json)重新运行双版本四笔原 TC 提交/补偿和十项身份拒绝，确认后台绑定采样没有改变 TLS/Pending/Undo 原字节恢复语义。全工作区与隔离反例证据见[健康门禁现场](../mysql-rm-host-health/README.md)。
