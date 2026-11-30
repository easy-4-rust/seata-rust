# Axum HTTP 身份传播与可选 SDK 接入验收

对应架构计划 P0 XID Propagation、V1 既有 HTTP 传播契约，以及 [Axum 契约](../../axum-http-propagation-contract.md)和[接入指南](../../axum-http-propagation-guide.md)。产品源提交 `daea948857dd57f1e7ff72d72db97d1444615b82`。这是一项增量验收，不代表全部计划完成。

## 已实现

`seata-axum` 提供真实 Axum 中间件、完整 HeaderMap 入站校验及出站替换/清理。请求上下文限定在 handler Future，外部身份只有 Participant 权限；无身份请求清除外层身份，取消、异常和正常返回均恢复上下文。重复/非法字段在业务执行和读取请求体前拒绝，错误响应不回显原值；出站失败保持原 headers。容量不足返回明确错误。认证应安装在外层；HTTP parser 已完成的空白处理属于框架边界。新任务及流式响应体不自动继承事务上下文。

SDK 仅在应用显式启用 `axum` feature 时引入框架。Axum 0.8.9、http 1.5.0 为精确版本；既有锁文件条目未改变，新增 16 个 registry 包及本地适配 crate。业务 SQL、Java Undo 和 SHA-256 原事务未修改，`experimental_changed_commit` 门禁保持原状。

## 实际验证

| 范围 | 证据与结果 |
| --- | --- |
| Windows 组件 | Rust 1.99.0 / 1.85.0 各 10 passed、1 ignored，严格 all-targets Clippy 通过。ignored 是需外部 Java/MySQL 的现场入口，另行执行如下矩阵。 |
| 默认工作区回归 | 两版各 928 passed、0 failed、276 ignored；这是默认配置，不能表述为全部 feature 验证。 |
| GNU/Linux 组件 | `gnu_20261130_101341_3e056407`：Ubuntu 实际运行两版各 10 项测试，共 20 项；两版严格检查通过。这部分没有运行 Java TC 数据库联试。 |
| Windows 原 TC 联试 | `20261130_100350_5dd4435a`：两版 × 同库/分库 × 提交/回滚/Java 失败/成功响应丢失，共 16 笔全局事务、28 个真实分支。四次成功 HTTP 响应丢失后原 TC 补偿双方；没有 HTTP 业务重试。 |
| 试运行 | `20261130_100206_1e149742`：1.99 同库提交 1 笔、2 分支，独立保留，不混入完整 16 笔计数。 |
| 编译源码反例 | `source-controls_20261130_095646_4a36a534`：两版基线各 10 项通过；跳过作用域、继承缺失身份、选首个重复值、保留陈旧出站身份，共八次实际编译运行，均在目标断言失败。 |
| 证据反例 | `audit/evidence-controls.json`：八项单字段削弱，重算整个 catalog 后仍被独立 verifier 拒绝；前后基线通过。 |
| 独立 SDK 消费者 | `sdk_20261130_102122_4155a350`：两次导出 ZIP 逐字节相同，搬迁至独立应用根后，两版的默认/Axum 四种配置均构建并运行。默认依赖树无 Axum，显式配置来自搬迁后的 SDK 路径。仅验证上下文、适配类型和 headers，数据库事务执行数为零。 |

现场 Axum 进程是实际框架 HTTP 参与者和 Java 转发器，不是第三个数据库分支。数据库操作由原 Rust Launcher/rbatis 与原 Java RM 完成；Java 仅从 HTTP 获得原 XID。保留实际进程句柄、原生二进制摘要、Windows 内核前后连接 PID/端口、原 Java 响应体、原 Undo、TC 帧及作用域退出记录。验证器核验原 TC/JAR、上下文 Participant 权限、无继承 deadline、出站恰好一个原身份、外层恢复和干净停止。中继重新生成 HTTP 响应头，不声称原 HTTP 帧逐字节不变。

SDK 首次试运行 `sdk_20261130_101740_1d4356a1` 因离线全平台 metadata 需要未缓存 Android 包停止；原始失败、旧 runner 和零消费者运行记录保留。最终 runner 将 metadata 明确限定实际 Windows target，未联网补装该包，四种实际消费进程均通过。

## 安全扫描与未完成范围

原始 cargo-audit 退出码为 1：完整锁文件含两个既有 RustSec 项，不能声明全锁清洁。新增包没有命中；受测稳定工具链未启用所报 nightly AVX512 路径，实际 Windows/GNU 全 feature 依赖图未启用 SQLite。未忽略告警、未升级至破坏 Rust 1.85 兼容的依赖。详见 [依赖审查](DEPENDENCY_REVIEW.md)及 `audit/dependency-review.json`，完整生产安全门禁保持开放。

认证/TLS 的应用策略、更多 RPC 框架、完整写入器、生产部署、长期容量、WP05–WP07、Phase 4 及 Phase 5–7 的剩余工作继续。这里没有开放默认有变化 COMMIT，没有完成整个 rbatis 插件生态，也没有以组件 Linux 测试替代 Linux 全链路验收。

## 复核入口

控制器 `tools/formal-source-junit/native_java_rust_http_global.py --axum` 与独立 `validate_java_rust_http_global.py` 保留原矩阵；源码反例控制器为 `axum_source_controls.py`；搬迁控制器为 `axum_sdk_consumer.py`。现场完整命令、stdout/stderr、编译器及原始来源在各 packet 中。`audit/executed-audit.py`、`audit/executed-final-audit.py`、`audit/validation.json` 和各 catalog 记录此次独立复核范围。
