# Phase 5：独立 TC

正式范围延续[架构计划](../architecture/SEATA_RUST_ARCHITECTURE_PLAN.md)；本次实现依据[会话存储契约](transaction-store-contract.md)。

## 当前实现

`server/seata_server` 提供真实 MySQL `TransactionStore`：类型化全局/分支会话、不可变身份、版本冲突检查、操作回执和删除墓碑。会话、SHA-256、版本及回执在同一数据库事务中提交。读取检查摘要和索引字段，恢复查询排除终态和停止态，支持显式条件交集及稳定游标。

COMMIT 发出后的错误单独返回 `CommitUnknown`。调用者保留原操作 ID，查询回执并使用原命令协调；回执暂缺不能证明原操作失败。迁移由部署者显式执行，构造存储不会建表。现有 Java TC/RM 表不受影响。

## SQLx 与 rbatis 的职责

现有 `crates/seata_orm_rbatis` 已提供业务侧 rbatis 输入、执行和有界读取适配，它使用原 RM 本地事务以保持业务与 Undo 的原子性。该模块继续保留。

TC 会话存储本次采用现有 SQLx MySQL 基础设施，直接表达同连接事务、行锁、版本检查及提交未知结果，并进行实际 TCP 丢 COMMIT 响应测试。这是当前实现选择，**没有证明 rbatis 无法实现，也没有证明 SQLx 在所有维度上更优**。

后续 rbatis TC 后端应实现同一 `TransactionStore` 契约，并通过相同的实际数据库测试：同事务提交回执、并发冲突、重复操作、删除墓碑、损坏拒绝、COMMIT 丢响应后的原凭据协调。不得仅凭 CRUD 示例或编译通过就替换后端。当前没有新增 rbatis TC 后端，也未声称完成该项比较。

## 验证与边界

实际测试由 `tools/formal-source-junit/tc_store_mysql_matrix.py` 使用独占 MySQL 容器执行，固定已缓存镜像，分别运行 Rust 1.99 和 1.85；归档执行源码、工具链、逐项命令、物理表结果和容器清理结果。测试账号仅用于该独占本机明文故障注入环境，不代表生产 TLS/账号策略验收。

最终现场：[执行与独立核验结果](evidence/mysql-store-20261201_144413_ecf5a012/audit.json)。四项真实 MySQL 用例通过；双版本默认工作区分别 956 passed / 284 ignored，ignored 不计为已验证的数据库场景；目标包双版本严格 Clippy 通过，格式检查通过。核验包含 88 个实际执行来源文件、载荷摘要/字段、每版本 5 条全局记录、6 条版本记录及 10 条原操作回执；原客户端、RM 和三方补丁源码相对 `771613d63444357fd1e3b0b08a9e241b871a58cd` 未变。

失败记录保留在同级 `mysql-store-20261201_143429_fbb4c803`（镜像摘要转录错误，未创建容器）及 `mysql-store-20261201_143507_36b54a50`（首次重放触发数据库错误）。后者暴露 SQLSTATE 与 MySQL 错误号混淆：现使用驱动的 `MySqlDatabaseError::number()` 精确识别 1062，而非把 SQLSTATE 与 `1062` 比较。`mysql-store-20261201_143818_81b81077` 是修复后的首轮通过现场，最终现场另包含注释及运行工具来源的补充。

数据库载荷是自有版本化 JSON 格式；Java 字段与状态码映射保留，内部文件格式不冒充 Java 序列化。SHA-256 检测数据损坏，不认证恶意数据库管理员。当前 API 是存储边界，状态转换审批属于后续协调器。

尚未完成：完整 Session Store 能力审计、Lock Manager、Recovery Engine、Retry Scheduler、Timeout Manager、TC 网络服务及 Java/Go/Rust 客户端对独立 Rust TC 的联试。Phase 6 集群/基础设施与 Phase 7 生态仍保持原计划范围；不得用本增量结果标记整个 Phase 5 或全部计划完成。
