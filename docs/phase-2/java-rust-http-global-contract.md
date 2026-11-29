# HTTP 传播与同一全局数据库事务

事实源：原架构 §5.2 的 P0 跨 Rust/Java RPC 传播和 §11 同全局事务、现有 HTTP 传播及 Java/Rust 同 XID 契约。本项把两条实际链路串联，不能用两个独立成功现场代替。

1. 正式 Rust TM 的原 Begin 创建唯一 Launcher/XID；真实 rbatis Executor 在原 MySQL AT 事务中修改并持久化 Undo/SHA/见证、原 RM 登记和报告。Rust 在 Launcher scope 内通过正式 `HttpXidPropagation::inject` 发出一次实际 HTTP 业务请求。
2. Java 使用固定原 HTTP 拦截器，从实际请求的原 TX_XID 绑定原 RootContext，再经原 DataSourceProxy/JDBC/RM 执行业务。Java 启动配置不得含 XID 或 Rust BranchId，不从文件信号读取事务身份。Java 只当 Participant，不创建 Java TM 或发送全局结束。HTTP 返回及业务错误后都由原拦截器清理工作线程。
3. 覆盖两种资源拓扑：同库同行 `10→11→31`，不同 schema 的 Rust `10→11` 与 Java `100→120`。提交保存结果；整体补偿恢复原值；同一行必须先补偿后登记的 Java 分支。Java 第二条 SQL 实际 1062 时，本地整体回滚且无 Java 成功登记/Normal Undo，Rust 结束原全局事务。
4. HTTP 正常提交、主动回滚、Java 本地失败及成功响应丢失四种模式，Rust 1.99/1.85 各覆盖两种拓扑，共 16 笔全局事务、28 个真实分支。丢失模式由独占透明 HTTP 代理接收 Java 完整原 200 响应，在独立 SQL 确认两个本地提交、原 TC 分支和原 Undo 后放行故障：交给 Rust 零响应字节并关闭连接。Rust 据 HTTP 未知结果选择原 XID 回滚，不重发业务请求；不能把丢失解释为 Java 本地未执行。
5. 文件仅用于独占测试的进程启动、独立观测和暂停/结束信号。正常业务判断来自 HTTP 返回体；响应丢失时 Rust 不读取 Java 观测文件补造成功。实际 HTTP 原请求/响应、双方内核 TCP PID、原 TC 帧、两种 Undo/原 Java parser、Rust SHA/见证/终态和独立 SQL 必须配对核验。
6. 本项不改变默认关闭的有变化 COMMIT、不启用未经批准的外部 TC 风险配置，也不把同 XID 的同行串联当成不同 XID 的共享锁风险验收。JDK HTTP/Servlet 桥和 Rust HTTP 编解码仅作传输夹具；正式 HTTP 传播 API、TM/RM、ORM、数据库执行器及原 Java 引擎实际参与。框架自动中间件、认证、TLS/代理配置、全部写入器和生产部署及完整 V1/后续阶段仍保持原门禁。
