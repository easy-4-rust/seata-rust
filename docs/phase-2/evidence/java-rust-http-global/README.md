# HTTP 与 Java/Rust 同全局事务

对应原架构 §5.2 P0 RPC 传播和 §11 同全局事务要求。[正式契约](../../java-rust-http-global-contract.md)、[最终原生现场](20261130_022242_131f3655/result.json)、[目标检查与证据反例](20261130_022242_131f3655/regression/result.json)。这次在同一运行中实际串联 HTTP 和双方数据库分支，补齐前两组独立现场之间的缺口。

Rust 使用正式 TM/RM、真实 rbatis Executor、原 AT MySQL 事务和正式 HTTP inject。Java 启动配置不含 XID 或 Rust BranchId；其原 HTTP 拦截器从实际 TX_XID 绑定原 RootContext，再由原 DataSourceProxy/JDBC/RM 执行业务。正常业务结果取自实际 HTTP 返回体，Rust 在响应丢失时不会读取 Java 观测文件补造结果。文件仅承担进程启动、独立观测和独占夹具暂停/结束信号。

```mermaid
sequenceDiagram
    participant R as Rust Launcher / rbatis
    participant H as 原字节 HTTP 代理
    participant J as Java 原 HTTP 拦截器 / RM
    participant D as 实际 MySQL
    participant T as 原 Java TC
    R->>T: 原 Begin / Rust 分支登记与报告
    R->>D: Rust 业务 / Undo / SHA / 见证原子提交
    R->>H: 一次 HTTP 业务请求 / 原 TX_XID
    H->>J: 原请求字节
    J->>D: 原身份下 Java 本地提交与原 Undo
    J->>T: 原分支登记 / 成功报告
    J-->>H: 完整原 HTTP 响应
    H->>H: 等待独立 SQL 核对双方已提交状态
    alt 成功响应丢失
        H-->>R: 零响应字节 / EOF
        R->>T: 原 XID 回滚 / 不重发 HTTP
        T->>J: 原二阶段补偿
        T->>R: 原二阶段补偿
    else 正常 HTTP
        H-->>R: 原响应字节
        R->>T: 提交或回滚原全局事务
    end
```

Rust 1.99.0/1.85.0 各执行以下八种组合，共 **16 笔原全局事务、28 个真实分支**：

| 拓扑 | 模式 | HTTP 返回前的独立 SQL | 最终业务值 | 每笔分支 |
|---|---|---|---|---|
| 同库同行 | commit | `10→11→31` | `31` | 2 |
| 同库同行 | rollback | `10→11→31` | `10` | 2 |
| 同库同行 | java_failure | Java 实际 1062，Rust `11` | `10` | 1 |
| 同库同行 | response_lost | 两个本地提交已见 `31`，原 200 被截留 | `10` | 2 |
| 不同 schema | commit | Rust `11` / Java `120` | `11 / 120` | 2 |
| 不同 schema | rollback | Rust `11` / Java `120` | `10 / 100` | 2 |
| 不同 schema | java_failure | Rust `11` / Java 本地回滚至 `100` | `10 / 100` | 1 |
| 不同 schema | response_lost | Rust `11` / Java `120`，原 200 被截留 | `10 / 100` | 2 |

响应丢失由独占透明 HTTP 代理实施：接收 Java 完整原 200，保留原字节和 SHA；独立 SQL 核对 TC 分支、业务、双方 Undo、Rust SHA/见证后才关闭客户端方向且交付零响应字节。四次均只接收一个业务请求，Rust 将 HTTP 结果记为 unknown 并结束原 XID。没有修改业务 SQL 或 Java 引擎来模拟“已提交”。同库同行的全部补偿场景均先完成后登记 Java 分支的首次成功补偿，再完成 Rust 分支。

HTTP 两端及原 TC 连接均通过 Windows `GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL` 关联实际进程。核验器配对原 Begin、登记、报告、全局结束、原回调与应答；Java 不发送 TM 登记/Begin/全局结束。两种原 Undo 共 28 条均交给固定原 Jackson parser 读取。独立 SQL 核对原字节、Rust SHA、见证、终态、最终值和 TC/Normal Undo 清理。

原 Java pin 为 `cba73e180fd8896a99df6415b859d275122feaa7`，原 TC JAR SHA 为 `aef2e8386c97deb78b45c6ad662ad601447def6f5c23537b7d5b1a314654c5d5`。HTTP 三个原类直接从该 pin 源码编译，Spring 依赖为已缓存 5.3.39，MySQL 为固定 8.4.13 镜像及 Connector/J 8.0.27。原类加载来源、依赖 SHA、编译后的类及两个实际 Rust 可执行文件的 SHA 保留在现场。Spring MockEnvironment 仅承载原配置，不替代 HTTP/RM/TC/数据库调用。

八项**离线证据反例**包括：从文件传入 XID、HTTP PID 错配、丢失响应被声称已交付、提前释放、unknown 被改为 received、业务重发、Java 上下文残留，以及 HTTP XID 改写。它们在独立副本重算 catalog（最后一项同时重算关联 SHA）后均因对应语义断言被拒绝；不计作额外真实产品故障或运行次数。

本次只新增联试、运行器、核验器与文档，没有修改生产事务代码。双版本新目标的严格 Clippy 和默认功能编译通过，未重复整个工作区；继承基线 [45feb1c6c](https://github.com/easy-4-rust/seata-rust/commit/45feb1c6c39563c4feab24cf6c4360a6b840e692) 的各 927 passed / 432 ignored，不能将该数字称为本次新统计。历史目录 `20261130_022148_c003a7ab` 是首个单场景探针，最终矩阵以上述现场为准。

本项完成所测配置的 HTTP 业务数据库串联。HTTP 编解码/监听和 Servlet 请求桥仍是夹具，没有声称实现 Spring/Axum 自动中间件。认证、TLS/代理策略、所有写入器封闭、完整 SQL/源测试迁移、公开有变化 COMMIT、生产部署、完整 V1/WP05/WP07 和后续阶段保持开放。同 XID 的同行串联不关闭被延期的不同 XID 共享锁风险门禁。

复核：`python -B tools/formal-source-junit/validate_java_rust_http_global.py docs/phase-2/evidence/java-rust-http-global/20261130_022242_131f3655`。
