# Phase 5：独立 TC

## 原Java TCC响应丢失后的TC强杀恢复（2026-12-11）

[实际强杀与审计](java250-tcc-tc-crash-guide.md)完成双GNU Rust1.99/1.85原Confirm／Cancel已执行但响应未达TC时，各两次PID1 SIGKILL／137，同容器原库重启，新内核PID、原JavaPID保持。原SDK60秒首次重连不改，十阶段RR核对离线原字节不变、同原分支重试、Fence只读去重、最终93／200／42回执／零残留；实际提交29修订／12尝试、回滚13修订／4尝试。68项离线反例及来源／真实清理核验通过；两次夹具时序失败保留。生产／SDK／Undo／依赖不改，未重跑完整工作区；Java与数据库同时故障、空回滚／悬挂和完整Phase5–7继续。

## 原 Java TCC 已执行响应丢失与 Fence 重试（2026-12-11）

[故障现场与审计](java250-tcc-response-loss-guide.md)在双GNU Rust1.99/1.85各丢弃原Confirm／Cancel首次成功响应，原TC持久重试同分支且原JavaFence不再调用业务。每版八阶段RR、修订3→4→6→9、attempt1、最终93／200／18回执／零残留通过；原帧交付清单、四个首次同事务及两个重复只读Fence事务独立核验。56项离线反例、329执行输入／223依赖／310原源码／75模块／GNU604来源及真实清理通过。生产／SDK／Undo／依赖未改，未重跑全工作区；空回滚／悬挂／跨进程故障与完整Phase5–7继续。

## 原 Java TCC 与默认 AT 分支报告兼容（2026-12-11）

[验收记录](java250-tcc-interop-guide.md)完成双 GNU Rust1.99/1.85 原代理 Try／Confirm／Cancel 与 Spring Fence 同事务；修复原 Java 报告默认 AT／空资源导致的 TCC 拒绝，原持久身份和授权不变。每版12对事务调用、10组合并消息、四组物理同事务、最终93／200及14回执／零残留；42项离线反例通过。实际双RED／GREEN每版6接受16拒绝、工作区971／981 PASS、GNU32数据库场景／4次信号检查通过，新604输入制品来源核验。原源码／失败现场保留，公开API／Undo不改；JavaTCC故障路径与完整Phase5–7继续。

## 原 Java 2.5 XA 两阶段提交／回滚（2026-12-11）

[契约](java250-xa-interop-contract.md)与[原JavaXA现场](java250-xa-interop-guide.md)补齐双GNU Rust1.99/1.85原DataSourceProxyXA/ResourceManagerXA互操作：独立gtrid/bqual/格式9752、PREPARE后外部不可见、原回调XA提交/回滚及最终93/200已核验。每版8个原合并请求/10对事务调用、324输入、217依赖/219原客户端源码/74模块来源和GNU602制品通过；38项离线反例、逐XID决议修正、独立审查、清理回归及六容器回收通过。原Java XA保持Registered/修订2→6，未套AT成功报告语义；生产/依赖版本不变，JavaTCC/XA恢复与完整Phase5–7继续开放。

## 原 Go TCC 上下文与 Fence 事务（2026-12-11）

[契约](go-tcc-interop-contract.md)与[原TCC现场](go-tcc-interop-guide.md)完成双GNU Rust1.99/1.85正常Try/Confirm/Cancel。原延迟报告更新中文receipt，TC持久分支/原回调applicationData逐字节一致；每版四个本地事务核对原Fence、动作与业务SQL同事务，Fence1→2/3、业务93/200、终态9/11及零分支/锁/Undo。340执行输入、845原文件/仅两运输候选及GNU602来源核验，38项离线反例、清理回归、独立审查与最终六容器清理通过。诊断文字修正前现场保留；TCC/Fence生产源码及依赖未改，重复/空回滚/悬挂/宕机、Java模式与完整Phase5–7继续开放。

## 原 Go XA 两阶段提交／回滚（2026-12-11）

[契约](go-xa-interop-contract.md)及[原XA现场](go-xa-interop-guide.md)补齐双GNU Rust1.99/1.85正常Go XA互操作：每版两个原XID/分支，经原驱动XA START/END/PREPARE、原TC回调XA COMMIT/ROLLBACK，阶段一外部金额未变，阶段二93/200、XA RECOVER/Undo/分支/锁清零。原空报告字段、类型3/提交状态5与原帧精确核对，339执行输入/原845文件/两运输候选及GNU602来源核验；32项离线反例、清理回归、独立审查与六容器清理通过。XA源码/Rust生产/依赖不变；XA恢复、TCC、Java XA与完整Phase5–7继续开放。

## 提交确认丢失后 SDK 宕机与超时接管（2026-12-11）

[契约](go-at-commit-ack-timeout-contract.md)及[最终证据](go-at-commit-ack-timeout-guide.md)完成双 GNU Rust 1.99/1.85 四组真实对照：原 SDK 在本地 COMMIT 错误后、TM 决议前被强退，新 RM 由 TC 原20秒超时任务接管。0009 候选补偿至200/Undo0；父候选状态13却仍193/Undo1。原COMMIT/OK、六阶段RR快照、两代PID/登记通道、无TM全局决议、持久任务、82项离线反例、独立审查及十二容器清理通过。生产与补丁不变，完整计划和其余Phase5–7继续开放。

## 本地 COMMIT 成功但 OK 丢失（2026-12-11）

[契约](go-at-commit-ack-loss-contract.md)及[最终证据](go-at-commit-ack-loss-guide.md)复现原 Go 错报 PhaseOneFailed 导致 TC 漏补偿；0009 隔离候选仅在提交前明确失败时报告。双 GNU Rust 1.99/1.85 四组真实原 COMMIT/OK、RR 快照、Seata 帧及 SQL 核验通过：基线保留 193/Undo 1，候选同分支补偿到 200/Undo 0。实际 RED/GREEN 与十个回归 PASS 条目、50 项离线反例、六项清理回归和十二容器清理通过。Rust 生产/Undo 格式不变；完整 SDK 与 Phase 5–7 继续开放。

## RM 补偿 UPDATE 执行中宕机（2026-12-11）

[契约](go-at-rm-inflight-rollback-contract.md)及[最终证据与范围](go-at-rm-inflight-rollback-guide.md)覆盖 TC/MySQL 持续运行时，旧 RM 在原反向 UPDATE 内等待并被强退，新 RM 从原 Undo 接续。双 GNU Rust 1.99/1.85 核验两次 SQL 尝试、仅一次提交，最终 100/200、Undo/分支/锁清零；单事务 RR 快照、十六项离线反例及独立审查通过。两旧 SDK 强退、两新 SDK 正常退出、两 blocker 释放及六容器清理，无 TC 重启；首个错误 SELECT 等待及触发器创建失败现场保留。完整计划与其余 Phase 5–7 继续开放。

## 新 RM 从未补偿 Undo 恢复（2026-12-11）

[契约](go-at-rm-pending-undo-contract.md)及[最终证据与范围](go-at-rm-pending-undo-guide.md)覆盖二阶段请求未送达时的 TC/共享 TM-RM 进程丢失。双 GNU Rust 1.99/1.85 中，新 RM 从原持久 Undo 锁定读取、一次补偿及同事务删除，最终总 Undo=0、TC 分支/锁清零；四进程/四连接/XID 绑定、十七项离线反例及独立审查通过。TC 先感知 SDK 退出后的可重试状态按真实时序核验，探针校验器假设失败保留。双版四次 TC 强杀、四旧 SDK 强退、四新 SDK 正常退出、六容器清理；完整计划和其余 Phase 5–7 继续开放。

## Go RM 冷进程恢复（2026-12-11）

[契约](go-at-rm-process-restart-contract.md)和[最终证据与范围](go-at-rm-process-restart-guide.md)覆盖原二阶段已执行、响应丢失后，TC 与共享 TM/RM 进程同时丢失。双 GNU Rust 1.99/1.85 中，新 Go 进程通过原数据源登记接续原分支，四进程/四连接/XID 独立绑定、十五项离线反例通过；双版四次 Linux TC 强杀、四旧 Windows SDK 强退、四新进程正常退出及六容器清理。原 GlobalFinished 保留，补偿仅一次。未补偿 Undo 的冷进程回放及其余 Phase 5–7 仍需继续验收，完整计划未完成。

## Go AT 二阶段响应丢失（2026-12-11）

[契约](go-at-response-loss-contract.md)及[最终证据与范围](go-at-response-loss-guide.md)记录原 RM 已完成操作/删除 Undo 后，成功响应丢失、TC SIGKILL/重启、同分支幂等重放。双 GNU Rust 1.99/1.85 通过，每版十一项离线反例拒绝；重复回滚保留原 Go GlobalFinished，实际补偿仅一次。新旧取证脚本的完整性异常清理缺陷先红后绿，修复后双场景×双版本重跑，八次强杀和十二容器清理独立核验。生产 Rust/依赖/SDK 候选不变，完整计划与其余 Phase 5–7 继续开放。

## Go AT 的 TC 强杀恢复与 EOF 重连（2026-12-11）

[恢复契约](go-at-tc-crash-contract.md)、[EOF 候选契约](go-eof-reconnect-contract.md)及[最终证据与范围](go-at-tc-crash-guide.md)记录原 EOF 不重连的失败，以及 0007+修订 0008 的双 GNU Rust 1.99/1.85 恢复。每版两次真正 PID 1 SIGKILL、同一 Go RM 原分支恢复、最终零 Undo/分支/锁通过；25 项目标回归、每版八项离线反例、四次强杀及六容器清理独立核验。初版重连风暴及修订红灯保留，最终每版五次桥接连接。仅为独立 SDK 候选，Rust/Cargo/持久格式未改；原 SDK 错误、mTLS 桥接、未覆盖的故障/SQL/gRPC 和 Phase 5–7 继续按范围验收，全计划未完成。

## Go AT 与独立心跳候选（2026-12-11）

[AT 契约](go-rm-at-interop-contract.md)、[心跳 future 候选契约](go-heartbeat-future-contract.md)及[原帧/SQL 与范围](go-rm-at-interop-guide.md)记录真实 AT 路径和原上游 PONG 删除业务 future 的自然失败。独立 0007 候选经原红灯/候选绿灯、双 Rust 真实提交/补偿及独立审计通过；仅改一个 Go Getty 文件，不能计为未修改原 SDK 全部通过。Rust 生产、依赖及 Java Undo 格式未改，旧回归执行来源复核后复用。更多 SQL、gRPC、真实 Go 故障恢复、完整 SDK 和 Phase 5–7 保持开放。

## 显式共享身份增量（2026-12-11）

[实施契约](go-rm-shared-channel-contract.md)、[API/配置与执行范围](tc-shared-identity-guide.md)及[独立审计](evidence/gnu-tc-shared-identity-20261211_104305_775ec636/audit.json)记录同一稳定实例的可选 TM/RM 联合授权，旧单角色行为保留。双版原 Go 同通道注册和原驱动读取通过；Windows 28 / GNU 30 项真实 MySQL、十组 SDK、四次 PID 1 信号、两次强杀恢复及 88 容器清理通过。完整工作区默认各 971 passed / 293 ignored，TLS 各 981 passed / 296 ignored，目标 strict/fmt 通过。Go 业务 AT 提交/Undo/补偿尚未完成，Phase 5–7 和全计划保持开放。

## 原 Go RM 失败基线（2026-12-11）

[契约](go-rm-shared-channel-contract.md)、[原帧/SQL 与下一步约束](go-rm-shared-channel-guide.md)记录原 AT 驱动同通道先 TM 后 RM 的实际拒绝。原 sql.Open 返回 nil 不能证明资源登记成功；双版独立审计验证 TM true/RM false、零事务副作用、上游原字节及两个容器清理。生产实现未改，Go RM 和共享授权仍未完成。

## 原 Go SDK 异步注册增量（2026-12-11）

[契约](go-native-registration-contract.md)、[执行说明与范围](go-native-registration-guide.md)及[独立审计](evidence/gnu-tc-async-registration-20261211_101731_0d0318ab/audit.json)记录最终双版本结果。注册消息的 oneway 仅允许匹配的注册响应，既有授权、编号/预算及 Java 合并语义保持。原 Go TM 提交/回滚/查询通过；原 Java 两种合并配置与实际 MySQL RM 回归通过。Windows 26 / GNU 28 项真实 MySQL、四次 PID 1 信号、两次强杀恢复及八组 SDK 现场全部清理，共 82 容器；工作区默认各 970 passed / 292 ignored，TLS 各 979 passed / 295 ignored，GNU 默认各 17 passed / 14 ignored（另行实际执行数据库用例）。全计划及完整 Go RM/共享连接仍开放。

正式范围延续[架构计划](../architecture/SEATA_RUST_ARCHITECTURE_PLAN.md)；本次实现依据[会话存储契约](transaction-store-contract.md)。

## 当前实现

`server/seata_server` 提供真实 MySQL `TransactionStore`：类型化全局/分支会话、不可变身份、版本冲突检查、操作回执和删除墓碑。会话、SHA-256、版本及回执在同一数据库事务中提交。读取检查摘要和索引字段，恢复查询排除终态和停止态，支持显式条件交集及稳定游标。

COMMIT 发出后的错误单独返回 `CommitUnknown`。调用者保留原操作 ID，查询回执并使用原命令协调；回执暂缺不能证明原操作失败。迁移由部署者显式执行，构造存储不会建表。现有 Java TC/RM 表不受影响。

## 全局行锁增量

依据[锁管理契约](global-lock-contract.md)，AT 分支登记现会在同一事务内取得完整行锁、保存分支并提交版本/回执。资源、表及原主键组成锁身份；同 XID 可重入，不同 XID 竞争。每个分支保留独立声明，最后一个声明释放才删除行锁。分支更新校验已有锁集合，损坏、丢失或换绑不能靠重登记自动修复。`LockManager::is_lockable` 是只读的即时检查，真正登记仍由唯一约束和事务仲裁。

部署时显式按序安装 `001_session_store.sql`、`002_global_locks.sql`、`003_retry_schedule.sql`。已有 AT 会话若没有对应锁声明，会被拒绝更新/释放；当前没有自动为历史记录补造锁或调度任务的迁移。升级前需停机核对已有记录并完成迁移方案，不能在运行中的旧 TC 库上仅建空表就宣称升级完成。自有表格式与 Java lock_table 独立。

锁键按 Java 的 `table:pk,pk;table:pk` 解析；保持复合主键原字节，重复行去重。非空畸形后缀整体拒绝，不返回已解析前缀。资源/表/主键分别最多 1024/256/512 字节，输入最多 4096 字符和 1024 行。NULL/空白锁键无锁，非 AT 分支不取得全局行锁。

[锁增量现场](evidence/mysql-lock-20261201_150013_2471793e/audit.json)：双 Rust 1.99/1.85 共八项实际 MySQL 用例通过，包括既有会话/全局 COMMIT 丢响应回归和新增锁竞争/AT 登记 COMMIT 丢响应。每版本独立 SQL 核对 9 条全局、11 条版本（含墓碑）、24 条回执、4 个 AT 分支、6 条行锁及 6 条声明。97 个执行来源文件与当前源码一致，独占容器已清理。目标包双版本严格 Clippy、默认测试及格式检查通过；默认测试的四项数据库用例均为 ignored，实际执行以矩阵记录为准。工作区依赖和既有客户端/RM 未变，完整工作区回归沿用下述 `6574d96fe` 增量基线，未重复声称本轮执行了完整工作区。

两项真实红灯证明已保留：原实现允许两个全局同时登记同一行；加入锁表后，孤儿声明仍能随全局删除而失去原身份。对应修复现都由实际数据库测试覆盖。中间现场还保留漏装新迁移的失败和修复后的通过结果。

## 持久二阶段恢复增量

依据[恢复引擎契约](recovery-engine-contract.md)，新增 `RecoveryEngine` 与原生 V1 `NativeBranchInvoker`。提交按分支 ID 正序，回滚逆序；使用原 XID、分支 ID、类型、资源、客户端及应用上下文。Begin/终态/全局停止不出站，STOP_RETRY 分支保留；仅在正确身份和成功响应前缀下解释二阶段状态。先持久分支完成标记，再删除分支并释放其锁声明，最后推进全局终态。已持久完成标记可直接清理，不重新调用 RM。

可重试失败、错误响应身份、Failed 前缀或出站超时保留原分支/锁并推进重试态；不可重试失败保留现场并推进失败态。超时回滚保留其专用终态。回调在途时外部版本或停止决议发生变化，旧恢复器返回冲突，不能覆盖新状态。数据库元数据提交不确定时查询原回执并验证原命令，不重新发送业务回调；恢复错误不证明 RM 尚未执行。

恢复保护采用基于数据库及 XID 的 MySQL 命名锁和专属物理连接，取消时关闭连接。连接继承池的原连接选项（包括数据库、账号、TLS），不占用元数据池槽位；不继承池的 `after_connect` 会话初始化，数据库必须在连接选项中明确配置。额外连接数量由恢复并发数决定，调度器的并发预算尚待后续实现。实际单连接元数据池测试验证了不会因恢复保护占槽而等待自身归还连接。

二阶段封闭后禁止登记新参与者。另修正重复版本行/行锁的共享锁升级路径：冲突时以不改变身份的自赋更新直接取得排他锁，随后仍逐字段校验身份和所有者。受控双连接测试真实复现旧路径的 1213 死锁；正式并发版本测试在两套工具链通过。

[恢复增量现场](evidence/mysql-recovery-20261201_152106_d62b8cd3/audit.json)：双 Rust 1.99/1.85 共十项实际 MySQL 用例通过。新增恢复用例覆盖原生 TCP 正逆序、保留原上下文、独立新池/新恢复器重开、错误身份、Failed 前缀、不可重试、已有完成标记、停止态、独占竞争/取消、真正丢响应超时和在途版本冲突；其中 TCP 对端是受控协议夹具，未冒充真实 RM 业务或完整 TC 网络服务。179 个执行来源与当前字节一致；每版本 13 个恢复全局、32 条恢复元数据回执及 5 个应保留分支均由独立 SQL 核对。全现场每版本 22 条全局、24 条版本、96 条回执、9 个分支、11 条行锁/声明；测试容器清理通过。双版本工作区各 956 passed / 287 ignored、严格 Clippy 和格式检查通过；真实数据库用例以矩阵记录为准。

单个 NativeBranchInvoker 绑定一个明确选择的客户端/资源/类型连接，构造不提供注册认证；目录化路由见下述 RM 入站增量。剩余门禁包括恢复元数据 COMMIT 丢响应的引擎级故障注入、真实进程杀死后的完整恢复、更多状态/模式覆盖、完整 TC 监听与三语言联试。命名锁不提供端到端恰好一次；断连后的相同身份二阶段重试仍要求 RM 幂等。

## 持久调度与事务超时增量

依据[调度契约](retry-scheduler-contract.md)，新增 `RetryScheduler`、`TimeoutManager` 和自有持久任务表。原全局创建、状态/版本和任务同步在同一事务内提交；普通分支更新只推进关联版本，不清空次数或退避。Begin 任务在严格超过 `begin_time + timeout` 后使用原版本推进 TimeoutRollbacking；边界相等不回滚，与提交竞争只允许一个决议。超时决议同事务生成原 XID 的恢复任务。

```mermaid
flowchart LR
    S["会话/版本/回执/任务<br/>同事务提交"] --> T["Begin 超时任务"]
    S --> R["已决议恢复任务"]
    T --> C["严格超时 + 原版本 CAS"] --> R
    R --> G["取得原 XID 恢复保护"]
    G --> P["先持久次数与下次时间"] --> E["复用恢复核心<br/>有界并发/原身份回调"]
    E --> B["可重试：持久退避"] --> R
    E --> F["终态：关闭任务"]
    E --> H["停止/预算：挂起并保留现场"]
```

每次出站前持久预留尝试并保存封顶指数退避。取消在预留之后仍会计入尝试，重开沿用原计数/时间；忙碌 XID 不消费尝试。预算耗尽只挂起任务，不能认定业务失败或冒充 Java 按时长产生的 RetryTimeout。StopRetry 和不支持的模式也挂起，普通分支报告不会自动恢复或清零；显式运维恢复入口仍待后续实现。终态保留任务历史供查询。

`run_once_at` 使用显式测试时钟；生产 `run`/`run_once` 读取数据库毫秒时钟。循环正常停止会排空当前有界批次，已停止或已关闭的停止通道不会启动新批次。硬取消关闭恢复保护，保留已提交预留；后台数据库/恢复错误返回宿主监督。并发预算 1–64、单类批次 1–1024；宿主仍须按数据库连接容量配置并发及硬停止期限。

调用示例（调用器沿用外部明确选择的原 RM 连接）：

```rust
let policy = RetryPolicy::new(100, 10_000, 12, 4, 128, 500)?;
let scheduler = RetryScheduler::new(store, invoker, policy, Duration::from_secs(3))?;
scheduler.run(stop_rx).await?;
```

[调度增量现场](evidence/mysql-scheduler-20261201_154324_a9a189b5/audit.json)：双 Rust 1.99/1.85 十二项实际 MySQL 用例通过；每个用例独占重置测试 schema，原生 TCP 为受控协议夹具。调度用例验证严格超时、持久退避/重开、预算不改业务终态、停止、同时派发、取消保留、提交/超时竞争、数据库时钟后台排空和损坏错误返回宿主；原字节恢复后同一任务继续完成。独立 SQL 每版本核对 11 条任务（7 关闭、4 挂起）、11 条全局/版本、64 条回执及 4 个应保留分支/锁；190 个执行来源与当前源码一致，容器清理通过。工作区各 957 passed / 288 ignored，目标严格 Clippy 与格式通过；ignored 不计为实际数据库验证。

完整门禁仍包括旧会话的任务/锁回填、运维恢复、Java 完整重试时长策略、真实进程杀死和引擎元数据 COMMIT 丢 ACK、跨 RM 路由及 TC 监听/三语言客户端联试。当前不能作为带有未完成旧事务的 TC 库的直接升级方案，也未完成全计划。

## RM 入站连接与原身份回调增量

依据[入站通道契约](native-rm-channel-contract.md)，`TcpConnection::accept` 可接管 RM 主动连入的 socket；`from_stream` 可接管调用者已完成所需握手的双向流。两者复用原编解码、有限等待表、回包能力和关闭机制，均不代表连接已认证。双方同时使用 wire ID 1 的请求仍按消息方向和原连接代际隔离；对端关闭后，已经发送的调用保持未知结果分类。

`RmChannelRegistry` 实现恢复器所需的 BranchInvoker，按原 client_id/resource_id/branch_type 精确路由。目录最多 4096 条，网络调用不持目录锁；替换要求匹配旧代际，清理也要求匹配，旧连接退出不能删除新路由。在途调用保留已选中的原句柄，不随目录替换迁移；无路由或缺少原身份时拒绝/保留待恢复状态，不猜测其他应用或资源。

宿主必须先验证注册角色、身份、资源，再调用 `replace`，并持有 TcpConnection 所有者；连接退出时使用其原代际 `remove`。目录只持句柄，不负责 socket 生命周期、注册认证或自动重连身份授权。现阶段没有实现 Java 完整候选通道回退策略，也不能由路由 API 推断一个任意 socket 已获 RM 权限。

```mermaid
flowchart LR
    RM["正式 ResourceManager<br/>主动连接/报告"] --> A["接受原 TCP 连接<br/>新代际/原生 V1"]
    A --> H["验收宿主核对注册字段<br/>生产注册处理器仍待实现"]
    H --> C["原客户端 + 资源 + 类型<br/>代际保护的路由目录"]
    DB["原 TC 会话/锁/回执"] --> E["恢复核心"] --> C
    C --> A --> RM
    RM --> J["RM 分支日志<br/>持久幂等结果"]
    J --> E --> F["持久终态<br/>清理分支与锁"]
```

[入站网络增量现场](evidence/mysql-native-rm-20261201_160609_78eecd40/audit.json)：Rust 1.99/1.85 十四项实际 MySQL 回归通过。新用例运行正式 ResourceManager、原生注册/报告、TC 持久恢复和 RM 分支日志：提交/回滚成功；同一分支重复提交不再执行资源动作；改变原应用上下文被 RM 拒绝；移除路由后保留原分支/锁，恢复同一已验证路由后继续完成。两版 RM 日志均为 596 字节且逐字相同，关闭 RM 后独立重开验证三个 Completed 状态。每版独立 SQL 核对三个全局、21 条回执、三个关闭任务，分支/行锁/声明均为零；251 个执行来源与当前字节一致，独占容器已清理。

该用例的注册/报告处理由受控宿主完成，全局由宿主直接持久化，尚未通过 TM Begin 创建；资源适配器是明确的动作计数夹具，RM 日志也不是 SQL Undo，不冒充真实业务 SQL 或完整独立 TC。新增四项接入传输测试和两项路由测试验证相同 wire ID、关闭、容量、跨身份/资源/类型拒绝、在途替换和迟到旧回复。双版本工作区各 963 passed / 289 ignored，传输 TLS 回归各 107 passed / 5 ignored，目标严格 Clippy 和格式检查通过。既有客户端收发/flush 逻辑逐字保留（规范三行换行），只新增流接管入口；其他 RM/客户端源码未改，服务端仅新增 RM 测试依赖。

该通道增量当时仍缺生产注册/认证、请求分发及持久发号；后续已由下述请求服务补充首期回环实现。远程 TLS、完整重连及多语言独立 TC 验收仍开放；既有客户端 TLS 回归不等同于 TC 服务端 mTLS 注册验收。

## TC 原生请求服务增量

依据[原生请求服务契约](tc-request-service-contract.md)，新增 `TcServer`、显式 `TcAccessPolicy` 和 MySQL 持久 `TcIdGenerator`。正式 TM 现在通过原生 Begin 创建全局，正式 RM 通过注册、分支登记与报告参与，TC 再持久化提交/回滚决议并复用恢复核心；此前直接创建全局的通道测试继续作为回归保留。

```mermaid
flowchart LR
    TM["正式 TM<br/>注册 / Begin / Commit / Rollback"] --> A["回环原生请求服务<br/>显式身份 / 角色 / 应用 / 组"]
    RM["正式 RM<br/>注册 / Register / Report / LockQuery"] --> A
    A --> ID["持久序列 / 原请求摘要回执"]
    A --> DB["原全局 / 分支 / 行锁 / 版本 / 回执 / 任务"]
    DB --> D["CAS 关闭 Begin<br/>保持原决议"] --> R["原恢复核心"]
    A --> C["已认证实例 / 资源 / 类型目录"]
    R --> C --> RM
```

[最终联试及独立 SQL 审计](evidence/mysql-request-service-20261201_164625_35e92056/audit.json)：Rust 1.99/1.85 共十六项实际 MySQL 用例通过。新服务用例覆盖错误凭据、注册前请求、角色/应用/组/资源越权、重复 wire ID 拒绝，以及正式 TM/RM 的 Begin、锁冲突、报告清空可选应用数据、提交、回滚和严格超时决议。原编号/摘要重放保持编号，改写摘要拒绝；再次执行迁移与独立重开不重置序列。RM 关闭后重开原日志验证两个 Completed，资源动作只有两次，日志不是 SQL Undo。

独立 SQL 每版核对三个全局状态 Committed/Rollbacked/TimeoutRollbacked，版本 7/6/3、16 条元数据回执、7 条发号回执、三个关闭任务；分支/行锁/声明均为零。331 个执行来源与待提交字节一致，独占数据库容器已清理。默认完整工作区两版各 964 passed / 290 ignored，目标严格 Clippy 和格式检查通过。ignored 不计为已执行数据库验收；数据库现场由矩阵单独执行。旧客户端、RM 与第三方补丁未改，Cargo.lock 仅为服务端增加正式 TM 测试依赖。

固定 Java 2.5.0 `DefaultCoordinator`、`DefaultCore`、`AbstractCore`、`RpcContext` 和 `ChannelManager` 用于请求职责、缺失全局 Finished、超时决议及可选报告字段的来源核对。Java 来源包 SHA-256 为 `65a6495a6f17aae8f7219dcc96ffd3303d9df33aec2fe55cc33d3e9656a15aa1`，标签提交 `989db47c77fcfdc60879821962be619ecbe6b70a`。数据库发号与稳定配置实例是 Rust 内部策略，不声称与 Java 编号算法或 ChannelManager 回退行为完全相同。

边界：仅回环 TCP、显式注入固定凭据、每注册帧一个精确资源；不代表 Java 认证插件、远程生产 TLS 或业务 SQL 验收。后台调度由宿主调用 `retry_scheduler` 并监督启动/停止。004 迁移仅适用已审计的全新编号域，不以当前 MAX 推断已删除历史编号。注册/请求总量有界；取消或提交未知时关闭通道，不将其伪装为明确业务失败。

仍需完成 TC mTLS/远程配置与启动入口、Java/Go/Rust 完整联试、合并请求与完整模式、旧编号/任务/锁升级、完整 Java 重试时长及 AT 异步策略、恢复元数据丢 COMMIT 响应与进程杀死恢复。Phase 5 及完整 Phase 6–7、全计划保持开放。

## TC mTLS 服务端增量

依据[mTLS 接入契约](tc-mtls-contract.md)，`tls` feature 新增 `TcTlsConfig`、`TcServerConfig::new_tls` 和 `TcServer::serve_tls`。只允许 TLS 1.3 并强制验证可信客户端证书；禁用恢复缓存和票据。DER 根/链/私钥有界，Debug 和错误不输出材料。握手先于原生注册及持久发号，错误连接只关闭自身；仍须通过原应用秘密、角色、组和资源授权，可信证书本身不授予业务权限。

```mermaid
sequenceDiagram
    participant Client as 正式 TM / RM
    participant TLS as TC mTLS 入口
    participant Auth as 注册授权
    participant Store as 原 TC 存储与恢复
    Client->>TLS: TLS 1.3 / 双向证书
    alt 证书 / 版本 / 握手期限失败
        TLS-->>Client: 关闭连接，不发号、不处理注册
    else 握手通过
        Client->>Auth: 原生注册 + 原应用秘密
        Auth-->>Client: 授权结果
        Client->>Store: 原生事务请求
        Store->>Client: 复用同一 TLS 连接的原身份回调
        Store-->>Client: 持久化后的事务结果
    end
```

[最终数据库矩阵与审计](evidence/mysql-tc-mtls-20261201_165902_8f6a7a64/audit.json)：双 Rust 1.99/1.85 十八项真实 MySQL 用例通过，包括原八项回归及新 mTLS 场景。明文、错误客户端 CA、错误服务端根/SAN、无客户端证书、TLS 1.2、停滞握手均被拒绝；在任何正常注册前，数据库序列仍为初值 1，全局表为空、路由数为零。可信证书配错误应用秘密仍注册失败。随后正式 TM/RM 完成 Begin、分支登记、提交/回滚及同 TLS 通道回调；资源动作恰为两次，独立重开 RM 日志验证两个 Completed。

停止测试先发送真实 ClientHello 并读取服务端 flight，确认连接已被接受且握手尚未完成，再验证服务在 500 ms 内停止、回收全部路由。原握手预算为 1 s，不能靠等待期限到期通过。发布地址测试复现并修复了 TLS 构造器接受通配/组播地址的问题；原回环明文构造器不变，TLS 专用配置误用明文 serve 在接受连接及数据库访问前拒绝。

独立 SQL 每版核对两个全局 Committed/Rollbacked，版本均为 6；12 条元数据回执、4 条发号回执、两个关闭任务，分支/行锁/声明均为零。335 个执行来源与当前字节一致，独占容器已清理。默认工作区两版各 964 passed / 290 ignored，TLS 工作区各 967 passed / 291 ignored；两种模式目标 strict Clippy 与格式检查通过。ignored 不作为真实数据库通过证据，实际场景在独立矩阵执行。旧客户端/RM/第三方补丁未改；仅为服务端链接已有 tokio-rustls，并增加测试 rcgen 依赖，无新依赖版本。

原生服务可以使用显式确定的非回环发布地址，但本轮实际网络验收仍在本机回环完成；没有宣称已部署远程生产服务。CA 与应用身份当前不自动按 SAN 映射，证书签发/续期/撤销与运行配置/CLI、Java/Go 互操作、完整合并消息/模式、历史迁移、进程杀死恢复与 Phase 6–7 仍开放。Java 2.5.0 `NettyServerBootstrap` 用于入站 pipeline 职责来源；该类未提供这里的强制 mTLS 策略，此策略是明确的 Rust 扩展。

## 独立 TC 进程宿主增量

依据[宿主契约](tc-host-contract.md)，新增 `seata-server` 二进制及 `TcHost` 装配。`check` 静态校验有界版本化 JSON 和独立秘密/TLS 文件，`migrate-fresh` 仅在独占全空数据库显式安装 001–004 和宿主迁移指纹，`run` 不执行 DDL。重复/非空/部分迁移现场拒绝；已有手动安装的库不被自动接管。MySQL DDL 不可事务回滚，失败现场须由管理员处置。

```mermaid
flowchart TD
    C["有界 JSON / 秘密文件 / TLS 材料"] --> K["check：仅本地校验"]
    C --> M["migrate-fresh：仅空数据库"] --> V["001–004 + 宿主版本指纹"]
    C --> R["run：校验版本 / InnoDB / 序列"]
    V --> R --> L["实际绑定 mTLS 监听"]
    L --> A["监听与原认证目录"]
    L --> B["同目录持久恢复调度"]
    A --> E["停止 / 任一后台失败"]
    B --> E --> D["通知同级、排空、关闭池"]
    D --> O["成功 stopped；失败静态错误/非零退出"]
```

[配置模板](tc-host.example.json)与[构建/初始化/运行说明](tc-host-guide.md)提供文件布局、数据库 VerifyIdentity、只限显式回环验收的明文数据库配置、总载荷预算、停止及结构化事件。TC 入站始终 mTLS；示例没有秘密或证书，不能直接当作已验收的部署配置。

[最终真实进程现场与独立审计](evidence/mysql-tc-host-20261201_171846_37696384/audit.json)：Rust 1.99/1.85 二十项真实 MySQL 用例通过。新的宿主用例实际启动编译后二进制的独占副本，核对 ready PID/地址；空库 run、重复初始化及错误版本拒绝均未自动迁移或重置编号。正式 TLS TM/RM 提交完成后，第二全局由真实后台超时调度补偿；干净停止后同库重启，第三全局继续发新编号并提交。

随后删除独占验收库的调度表制造真实后台数据库故障，宿主输出脱敏失败、非零退出并释放端口；验收程序恢复原表及全部原任务字段后再次启动、正常停止。恢复由操作者模拟，宿主没有自动 DDL/回填。每版资源动作仅两次，适配器为计数夹具，不冒充真实业务 SQL。二进制 SHA、原场景命令和来源均归档；本轮不声称覆盖强杀在途事务。

独立 SQL 每版核对三个全局 Committed/TimeoutRollbacked/Committed（版本 6/6/3）、15 条元数据回执、5 条发号回执、三个关闭任务；超时任务恰有一次持久尝试，重开后 next_id=9。宿主版本指纹从原 001–004 字节独立重算相符，自有十表均为 InnoDB，分支/行锁/声明为零。352 执行来源与待提交字节一致，数据库容器清理通过。默认工作区两版各 964 passed / 290 ignored，TLS 各 971 passed / 292 ignored；两种模式目标严格 Clippy、格式检查通过，ignored 不计为实际数据库验收。旧客户端/RM/第三方补丁及依赖版本/边未改，仅启用已存在的 Tokio signal 能力。

配置测试还验证未知字段、角色、发布地址、过大配置、非回环明文数据库和载荷乘积预算拒绝；停止信号的 false 更新不会误停。Windows 真实进程使用显式 stdin 停止，不冒充 Unix 信号测试。生产远程发布、Linux 运行、数据库 TLS/窄授权、证书运维、Java/Go 互操作、完整协议/模式、历史升级、强杀恢复与 Phase 6–7 仍开放，全计划未完成。

## GNU Linux 宿主与强杀恢复增量

依据[Linux 宿主验收契约](tc-host-linux-contract.md)，复用既有 GNU target、隔离的 Rust 1.85 标准库及固定缓存 Ubuntu/MySQL 镜像。初次 Linux 静态配置测试实际因硬编码 Windows 临时目录失败；现为测试夹具增加显式挂载根和可执行文件映射，清理先核对独占目录归属。Linux 材料均落在宿主 D/E 盘挂载，生产源码、配置契约和依赖未修改。

```mermaid
sequenceDiagram
    participant TM as 原正式 TM
    participant TC as 独立 TC 进程
    participant DB as 原 MySQL 会话/锁/任务
    participant RM as 原正式 RM/日志
    TM->>TC: Commit 原 XID
    TC->>DB: 持久 Committing / 版本 3
    TC->>RM: 原分支回调进入资源动作
    Note over TC: 实际 SIGKILL / signal 9
    TC--xTM: 连接断开
    Note over TM: 原 XID 的 UnknownOutcome
    RM->>RM: 完成原动作并持久原日志
    Note over TC: 同配置、同库重启
    TC->>DB: 读取原决议和恢复任务
    TC->>RM: 重试原 XID/分支/上下文
    RM-->>TC: 原日志 Completed
    TC->>DB: 持久 Committed、清理分支和锁
```

[GNU 最终执行与独立审计](evidence/gnu-tc-host-20261201_173229_8969758c/audit.json)：双 Rust 1.99/1.85 共 22 项真实 MySQL 用例通过，覆盖原存储、COMMIT 丢响应、锁、恢复、调度、原生请求、mTLS、独立宿主及新强杀恢复。每版 GNU 默认运行 16 个测试可执行文件，11 passed / 11 ignored；这 11 个数据库 ignored 用例再在独占实际数据库中逐项执行，不以 ignored 充数。GNU 目标 strict Clippy 通过，ELF64/x86-64、编译器标记、链接器和 1.85 标准库来源核对通过。

新用例保持正式 RM 和其原日志运行，在 TC 已持久 Committing（版本 3）、分支及行锁后真实 SIGKILL TC；OS 退出信号为 9，原 TM 返回带原 XID 的 `UnknownOutcome`。重启同配置 TC 后由持久调度器继续原分支，资源计数各为 1，独立重开 RM 日志验证原身份 Completed。独立 SQL 核对终态 Committed、无剩余分支/行锁/声明、两个发号回执；1.99 最终版本/回执数为 8、持久尝试 2，1.85 为 6、尝试 1，均完整记录。两版 RM 日志均 202 字节，因原 XID 不同不要求字节相同。

宿主用例另外向真实子进程发送 SIGINT/SIGTERM。再分别将 TC 本身作为 Ubuntu 容器 PID 1，外部核对 ready PID=1、原镜像及 owner 后发送信号；两版四次 PID 1 停止均输出 stopped、退出码 0，并以同库再次启动。GNU 共 59 个跟踪容器按原标签/镜像清理并核对不存在。

[Windows 宿主回归现场](evidence/mysql-tc-host-windows-20261201_173517_acdcbc7a/result.json)两版真实进程用例通过，继续验证初始化、后台故障失败退出、恢复原任务后再启停。默认完整工作区各 964 passed / 290 ignored，TLS 各 971 passed / 292 ignored，strict/fmt 通过。GNU 591 个、Windows 353 个执行来源与当前字节一致；Windows 独占数据库容器也已清理。测试根/执行路径只影响夹具，原 TC/RM/客户端生产源及 Cargo/第三方补丁均保持 `50adee549` 基线。

边界：这是固定 Ubuntu 容器内的 Linux 实际进程、信号和单 TC 强杀验收；资源适配器仍为计数夹具，没有声称真实业务 SQL、RM 同时崩溃、TC 元数据 COMMIT 丢响应、长期负载、生产远程发布或三语言兼容已完成。Java/Go、数据库 TLS/窄授权、证书运维、历史升级、完整协议/模式及 Phase 6–7 继续开放。

## 显式客户端证书授权增量

依据[证书授权契约](tc-certificate-auth-contract.md)，增加 `TcCredential::for_certificate` 及宿主 `auth_mode=peer_certificate`，旧构造器和 JSON 继续使用 shared_secret。每连接的指纹只从已验证的同一 mTLS 叶证书 DER 计算；明文没有指纹，注册消息或转发字段不能提供证明。授权仍精确匹配应用、组、角色、稳定实例及资源，extraData 在证书模式只是有界元数据。

```mermaid
flowchart LR
    TLS["同一 mTLS 连接<br/>验证客户端证书"] --> SHA["叶证书 DER SHA-256"]
    SHA --> PIN["显式 peer_certificate 授权项"]
    REG["原生注册角色 / 应用 / 组 / 资源"] --> PIN
    PIN --> ID["原稳定实例与有界资源目录"]
    CONFIG["配置选定 shared_secret"] --> SECRET["原秘密校验"] --> ID
    ID --> FLOW["原 TM/RM 事务与回调"]
```

[配置与 API 说明](tc-certificate-auth-guide.md)记录模式选择、字段互斥、叶证书摘要及复用证书的授权组合。仅 CA 受信、其他有效叶证书、错误身份/资源、明文或把正确证书用于跳过共享秘密均被拒绝。证书模式需要显式配置，不能从空秘密或 metadata 自动启用；缺模式、混合字段、非法/全零指纹拒绝，错误和 Debug 不输出材料。

固定 Java 2.5.0 [原注册来源](evidence/gnu-tc-cert-20261201_175408_2613ce61/java-registration-source.json)核对了四个未修改源文件：TM 默认动态签名元数据及 RegisterTMRequest 的 vgroup/ip 附加项，RM 默认资源注册没有这里的原始共享秘密字段。来源包 SHA 与固定标签提交均复核。该事实说明需要显式授权策略；本增量没有执行 Java/Go SDK 网络调用，也没有实现或声称验证 Java V4 签名。

[双平台最终审计](evidence/gnu-tc-cert-20261201_175408_2613ce61/audit.json)：Rust 1.99/1.85 在 Windows 合计 22 项、GNU 合计 24 项真实 MySQL 用例通过。新场景实际启动独立 TC，配置两个受信客户端 CA；另一有效叶证书完成 TLS 后仍收到原生注册拒绝。错误应用/组/角色/资源、明文证书模式及共享秘密绕过拒绝后，全局/分支/锁/声明仍为空；随后无秘密 extraData 的正式 Rust TM/RM 完成提交/回滚和原身份回调，资源各执行两次，独立重开 RM 日志核对两个 Completed。

Windows 新用例独立 SQL 核对每版两个终态、版本均为 6、12 条元数据回执、4 条发号回执及两个关闭任务，无剩余分支或锁；原共享秘密、初始化/故障退出和 mTLS 拒绝回归均通过。GNU 再次验证原决议下实际 SIGKILL/UnknownOutcome/原 RM 日志恢复，终态每版版本及回执均为 6、尝试一次；容器 PID 1 的四次信号停止通过，65 个 GNU 跟踪容器和 Windows 独占容器均清理。

默认完整 Windows 工作区两版各 965 passed / 290 ignored，TLS 各 973 passed / 293 ignored；GNU 每版 18 个默认测试可执行文件合计 13 passed / 12 ignored，ignored 数据库用例另行实际执行。Windows 默认/TLS 与 GNU 目标 strict Clippy、格式检查通过。595 GNU / 357 Windows 执行来源与待提交字节一致；服务端生产变更限于显式授权项、握手指纹传递和宿主配置装配，客户端/RM、持久格式及依赖保持原基线。

这是实际 SDK 互操作的注册前置能力。Java/Go 原版 SDK 的完整网络、协商/合并消息、聚合资源、原业务 SQL、生产证书签发/续期/撤销与动态刷新、历史升级及 Phase 6–7 仍开放，全计划未完成。

## SQLx 与 rbatis 的职责

现有 `crates/seata_orm_rbatis` 已提供业务侧 rbatis 输入、执行和有界读取适配，它使用原 RM 本地事务以保持业务与 Undo 的原子性。该模块继续保留。

TC 会话存储本次采用现有 SQLx MySQL 基础设施，直接表达同连接事务、行锁、版本检查及提交未知结果，并进行实际 TCP 丢 COMMIT 响应测试。这是当前实现选择，**没有证明 rbatis 无法实现，也没有证明 SQLx 在所有维度上更优**。

后续 rbatis TC 后端应实现同一 `TransactionStore` 契约，并通过相同的实际数据库测试：同事务提交回执、并发冲突、重复操作、删除墓碑、损坏拒绝、COMMIT 丢响应后的原凭据协调。不得仅凭 CRUD 示例或编译通过就替换后端。当前没有新增 rbatis TC 后端，也未声称完成该项比较。

## 验证与边界

会话存储初始测试由 `tools/formal-source-junit/tc_store_mysql_matrix.py` 使用独占 MySQL 容器执行，固定已缓存镜像，分别运行 Rust 1.99 和 1.85；归档执行源码、工具链、逐项命令、物理表结果和容器清理结果。测试账号仅用于该独占本机明文故障注入环境，不代表生产 TLS/账号策略验收。

会话存储增量现场：[执行与独立核验结果](evidence/mysql-store-20261201_144413_ecf5a012/audit.json)。四项真实 MySQL 用例通过；双版本默认工作区分别 956 passed / 284 ignored，ignored 不计为已验证的数据库场景；目标包双版本严格 Clippy 通过，格式检查通过。核验包含 88 个实际执行来源文件、载荷摘要/字段、每版本 5 条全局记录、6 条版本记录及 10 条原操作回执；原客户端、RM 和三方补丁源码相对 `771613d63444357fd1e3b0b08a9e241b871a58cd` 未变。

失败记录保留在同级 `mysql-store-20261201_143429_fbb4c803`（镜像摘要转录错误，未创建容器）及 `mysql-store-20261201_143507_36b54a50`（首次重放触发数据库错误）。后者暴露 SQLSTATE 与 MySQL 错误号混淆：现使用驱动的 `MySqlDatabaseError::number()` 精确识别 1062，而非把 SQLSTATE 与 `1062` 比较。`mysql-store-20261201_143818_81b81077` 是修复后的首轮通过现场，最终现场另包含注释及运行工具来源的补充。

数据库载荷是自有版本化 JSON 格式；Java 字段与状态码映射保留，内部文件格式不冒充 Java 序列化。SHA-256 检测数据损坏，不认证恶意数据库管理员。当前 API 是存储边界，状态转换审批属于后续协调器。

尚未完成：完整 Session Store/Lock Manager/Recovery Engine/调度能力审计、Java 回滚锁 fail-fast 和完整重试时长策略、历史 AT/调度升级、运维恢复、完整 TC 网络服务及 Java/Go/Rust 客户端对独立 Rust TC 的联试。Phase 6 集群/基础设施与 Phase 7 生态仍保持原计划范围；不得用本增量结果标记整个 Phase 5 或全部计划完成。

## 原 Java 2.5 TM 默认合并互操作增量

[联试范围与重放](java250-tm-interop-guide.md)、[合并准入契约](tc-merged-dispatch-contract.md)和[最终独立审计](evidence/gnu-tc-merged-20261201_183716_e267fcc9/audit.json)：原 DefaultTransactionManager、Netty、V1 编码器及序列化器实际连接 Rust TC，双 Rust 1.99/1.85 × 无合并/默认合并四组通过。每组十个 XID、三十次原 SDK 调用及三十条元数据回执；默认合并实际出现三个八子请求帧，父/子编号、响应顺序、事务名称到 XID 的关联与物理 SQL 的终态/版本/SHA 均独立核对。212 个运行时 JAR 与固定 2.5 发行归档逐一匹配。

新增平面合并准入一次预留父子编号，拒绝畸形、嵌套、重用及超预算；原子性只指准入，不把子事务批次称为数据库原子事务。传输仅允许原 Java MergedWarp oneway 的匹配 MergeResult 回复，普通 oneway 保持拒绝。真实数据库验证拒绝批次不部分写入、混合成功/明确失败的结果分离、后续历史子编号重用拒绝。

双 Windows 24 / 双 GNU 26 项真实 MySQL 用例、四次 PID 1 信号及两次 TC SIGKILL 恢复通过，最终现场共 74 个容器清理。598 GNU/360 Windows/每组 318 Java 来源与当前字节一致。双版本工作区默认各 968 passed / 291 ignored、TLS 各 976 passed / 294 ignored，目标严格 Clippy 与格式检查通过。全工作区 fmt 在 Windows 超过命令行长度上限，逐包检查另发现三个未改动包的既有格式差异，详细记录保留在审计现场；不声称工作区格式全绿。

桥接器显式提供 mTLS，不能当作 Java SDK 原生 TLS；Java V4 签名、原 Java RM/真实业务 SQL、合并中途未知结果的专门故障注入、Go、完整协议/多端点和 Phase 6–7 仍开放，全计划未完成。

## 原 Java RM / MySQL AT 互操作增量

[原 Java RM 真实 SQL 联试](java250-rm-interop-guide.md)与[独立审计](evidence/java250-rust-rm-20261201_190557_757e4a86/audit.json)：双 Rust 1.99/1.85 中，原 RMClient、DataSourceProxy、ConnectionProxy、原 Jackson Undo 和原二阶段 handler 对实际 MySQL 完成提交与回滚。每版十次 TM/RM 调用、十个默认合并帧、两个原分支回调；业务 100→93→93 与 200→193→200，TC 版本均 3→7，最终各十四回执及零 Undo/分支/锁。321 执行来源逐字节核对、74 原模块文件、219 Maven 客户端来源及 217 实际运行时 JAR 通过独立核验；两个最终现场容器回收。四项离线校验器篡改反例均拒绝。Rust 生产代码/Cargo 依赖/持久格式未改；本轮补原 Java 宿主及验收工具。

前一增量的运行时 JAR 数量更正为 212；234 是整个发行归档多个服务的去重名称数。实际 Java RM/TC 崩溃恢复、多资源/端点、更多 SQL/模式、Go、完整协议及 Phase 6–7 仍开放；显式桥接不代表 Java 原生 TLS，全计划未完成。
