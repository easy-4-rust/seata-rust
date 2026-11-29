# MySQL RM host 的 Pending 接管与 Undo 摘要恢复

[正式宿主契约](../../../phase-1/mysql-rm-host-contract.md)、[原 Undo 摘要兼容契约](../../../phase-2/mysql-first-phase-commit-contract.md)、[现场证据包](20261128_235113_7ff9e3a7/)。本增量补齐宿主契约中的双版本、双方向进程恢复现场，未修改生产事务引擎或 Java Undo 格式。

Rust 1.99.0 与 1.85.0 分别执行提交和回滚，共四笔真实原 Java TC 全局事务。业务使用正式 rbatis Executor 在同一 MySQL 本地事务 UPDATE 10 → 11，再经原准备、锁、原子 Undo/SHA-256、提交见证和成功报告。独立 SQL 同时核对业务、Normal Undo 原字节、持久摘要以及原 TC 分支和精确锁键。

原生产者关闭 RM 后继续持有原 TM，全局结束仅发一次。第一宿主使用正常功能构建，收到原 TC 回调后先同步 Pending；控制行锁屏障阻止数据库效果，观察 Pending 指标后由运行器杀死该自有进程。生产者重开同一日志并断言 Pending，保留原日志字节，再释放屏障。

Undo 仅追加一个 ASCII 空格，JSON 语义保持相同而 SHA-256 改变。第二宿主接管原日志，原 TC 对同一分支重试，正式 recover 调用失败并返回可重试状态：提交 6、回滚 9。独立 SQL 确认业务仍为 11、Normal Undo 仍为改写字节、原摘要不变且控制终态未推进。随后恢复精确原字节，第二宿主 PID 不变，原 TC 再次重试后成功（提交 5、回滚 8）；提交保留 11，回滚恢复 10，并保留原回滚围栏。最终原 TC 全局/分支/锁及 Normal Undo 全部清空。

第二宿主有序停止，核对 clean stopped、退出码 0、监听关闭。再次重开同一日志断言原分支 Completed，Pending=0、Completed=1；最终日志以前述 Pending 原字节为前缀，未通过替换文件伪造恢复。原 Java JacksonUndoLogParser 对四个 Undo 全部字段重读/重编码，独立核对原 XID、BranchId、UPDATE 及 INT 主键/值的前后镜像。状态数值从固定原 Java BranchStatus 源提取，避免把本地枚举顺序当作协议。

透明中继只记录并转发原帧、FIN 和断线，不合成协议响应。记录可逐连接归属到生产者、第一和第二宿主；连接重置仅允许被杀第一宿主的空缓冲 Windows 10054。独立 verifier 核验全部 catalog/源码/依赖摘要、唯一 Begin/End/BranchRegister、原登记回执、回调身份、拒绝后成功、数据库与日志事实。双版本全工作区各 895 passed / 423 ignored；新增现场测试默认忽略，但本包已直接执行四次。client/host 严格 Clippy 和正常宿主不启用 experimental_changed_commit 的依赖图通过。

运行：`python -B tools/formal-source-junit/native_rm_host_recovery.py`；核验：`python -B tools/formal-source-junit/validate_rm_host_recovery.py --evidence <包路径>`；回归：`python -B tools/formal-source-junit/rm_host_recovery_regression.py --evidence <包路径>`。历史包需在对应提交源码下核验。

现场明确使用回环 TC 明文和数据库 TLS 例外；宿主 mTLS 材料/握手、证书轮换、权限撤销、持续负载和 Linux 部署仍需另行验收。旧记录版本 1–3 兼容性沿用已取得的摘要迁移证据，本包不重新声称覆盖旧记录。完整 WP05/WP07、公开 changed-COMMIT 生产门禁和 Phase 5–7 继续开放。
