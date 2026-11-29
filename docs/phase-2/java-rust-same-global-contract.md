# Rust 与 Java 参与同一全局事务

事实源：原架构 §11 的“Rust 服务与 Java 服务可以组成同一个全局事务”，以及现有严格写入器准入、WP05/06 契约。不同 XID 的锁竞争、单语言多个分支和手工填充 Undo 不能替代本项。

1. 固定原 Java TC、原 Java RM/DataSourceProxy/Connector/J 与正式 Rust TM/RM/rbatis 原事务执行器共同运行。只有 Rust Launcher 发出一次 GlobalBegin；Java 仅通过原 RootContext 绑定该成功 XID，不创建或结束另一全局事务。进程间传递为独占回环夹具的有界文件信号，不冒充生产 HTTP/RPC 接入。
2. 两种物理拓扑：不同 schema/资源，以及相同 schema/同一资源同一行。Rust 先提交 `10→11`；同资源 Java 在同一 XID 下再执行 `11→31`，不同资源 Java 执行 `100→120`。真实 BranchId 各不相同，原 TC 必须登记同一个 XID 的两个分支。相同 XID 的持锁不应被误当成不同事务冲突。
3. 两者都在原事务中执行严格资源/JDBC 准入。Rust 的业务、Java 格式 Undo、SHA 与见证原子提交；Java 使用原 Undo 写入及真实原 RM 回调，不将 Rust 恢复控制行或摘要伪造到 Java 分支。Java 明确启用原成功报告配置并实际核对生效，双方成功报告和分支帧分别记录。
4. 提交保存两份业务结果；回滚恢复两份原值。同资源连续修改必须先补偿后登记的 Java 分支，再补偿 Rust，不能靠修改镜像或吞掉脏数据校验完成。Java 参与者在本地第二条 SQL 发生真实 1062 时，第一条修改整体回滚、无该 Java Normal Undo 或成功登记，Rust Launcher 结束原全局事务并补偿先前 Rust 分支。
5. Rust 1.99.0/1.85.0 各运行两种拓扑的 commit/rollback/java_failure，共 12 笔原全局事务。独立 SQL 核对原分支/锁/Undo/摘要/终态及业务值；原 Java parser 读取两种写入器的 Undo。原包和 Windows TCP PID 将请求、登记/报告、回调及应答绑定到各实际进程，禁止 Java 额外 Begin/全局结束。
6. 本项是固定进程/驱动/配置的同全局事务验收。完整生产 RPC 上下文、全部写入器、其他 TC/驱动/JDBC 配置、并发/崩溃矩阵、公开有变化 COMMIT、完整 V1/WP05/WP07 与 Phase 5–7 保持原门禁，不以测试夹具计为这些交付。
