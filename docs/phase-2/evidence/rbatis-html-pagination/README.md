# 原生 HTML 与手写分页模板验收

后续[单层派生 COUNT 逗号分页](../rbatis-derived-pagination/README.md)已补齐该受限形状并重新验证原 TC、双平台、参数顺序和 SDK。下文剩余范围中的单层派生项由此更新；进一步嵌套、更多 SQL 形状和完整生态仍开放。

对应 [rbatis 契约](../../rbatis-mysql-contract.md)的 HTML/手写模板增量，产品源提交 `c6e03e2f9`。使用原 `#[rbatis::html_sql]` 的 `Page<T>` 自动分页、原 `htmlsql_select_page!` 和带 do_count 分支的 `pysql_select_page!`；没有创建另一业务池或自行实现宏。

## 已实现

`RbatisMySqlPageExecutor` 继续独占拥有原 AT 执行器，PageIntercept 只接收原生宏的 count/select 标记。SQL 进入新的密封 `MySqlPageTemplate`：先核验完整原词法与 AST，再等价规范化内建 COUNT(1) 和顶层 MySQL LIMIT offset,count；通过原 SELECT/COUNT 守卫后，才改动 AST 的统计投影、排序和分页节点。最终 SQL 再次通过原守卫。

双占位符逗号分页明确重排末两个原绑定，其他绑定按原序移动；混合字面量/占位符保留正确顺序。统计删除分页前先检查原分页参数预算。字符串中的 order by、limit、from、问号均作为 AST 字面量保留，不通过字符串搜索截断 SQL。COUNT(column)、COUNT(NULL)、限定/加引号的函数、UDF、窗口、控制语句和原不支持形状继续拒绝。

普通 `MySqlSelectRecognizer` / `MySqlCountRecognizer` 的原准入保持，包括普通 COUNT API 继续拒绝 COUNT(1)；这种等价转换只属于显式模板计划。原事务交还、一次性状态、未轮询 future、取消、配置拒绝及重复/重叠调用策略保留。Java Undo 格式、SHA 同事务持久化和默认 COMMIT 门禁未改。

```mermaid
flowchart LR
    M[原生 HTML/Python 宏] --> T[完整 token 与 AST 核验]
    T --> N[COUNT1 / 逗号分页等价规范化]
    N --> G[原只读守卫]
    G --> B[绑定换序并校验原预算]
    B --> A[AST 统计或分页节点处理]
    A --> F[最终只读守卫与精确绑定]
    F --> TX[同一个原 AT 事务]
    TX --> R[交还原执行器继续准备/提交/回滚]
```

## 实际结果

| 证据 | 结果与范围 |
| --- | --- |
| `red_20261130_112016_b4d33272` | Rust 1.99/1.85 的旧适配器在真实 MySQL 上均拒绝手写 HTML COUNT(1)，两次原生失败及独立 SQL 保留。 |
| `green_20261130_112939_b86a6d5b` | 两版真实数据库通过。每版执行三种宏 × 五组场景：第三页、中文结果、超出末页、零匹配、无统计；另验证包含 SQL 关键词/问号的字面量谓词、COUNT(note) 拒绝。首个查询后外部连接提交第四行，原三种宏始终在同一 RR 快照看到三行；原执行器身份和 NULL 保留。 |
| `20261130_113220_eee5fa1c` | 两版 × 提交/补偿 × 原生 INSERT/UPDATE/DELETE，共 12 笔固定原 Java TC 事务。三种模板在同一未提交事务内共调用 36 次，读取真实自身写入结果后交还原执行器；原 Undo/SHA、精确锁、原 Java parser、同分支回调及最终物理数据通过独立 verifier。 |
| `core-controls_20261130_113437_ef64a44a` | 两版核心模板测试各七项通过；禁用参数换序、删除原预算检查、跳过 token 保真、遗漏 COUNT(1) 转换，八个实际编译的程序均在原目标测试断言失败。 |
| `compatibility_20261130_113855_11cd48e9` | Windows 原工作区、隔离适配器基线与 GNU 的数据库测试各八次通过。三组都覆盖旧分页入口、真实重叠锁屏障/伪造标记/深参数，以及本次 HTML 入口。另有八个实际编译的旧状态/预算/拦截器故障程序在目标断言失败。 |
| `sdk_20261130_114851_81ed16a5` | 两次导出 ZIP 相同，搬迁 SDK 后两版的默认/Axum 四种配置实际构建运行，来源指向搬迁后的 SDK；新 AST/执行器源码与提交 blobs 一致。只验证源码、类型和上下文消费，数据库事务数为零。 |
| `audit/validation.json` | 两版完整默认工作区各 935 passed、0 failed、280 ignored；280 项没有计为默认运行通过。指定现场入口另行实际执行。Windows 两个受影响 crate 的 all-targets/all-features 严格检查与 GNU default all-targets 严格检查通过；导出器十项测试通过。八项 HTML 证据削弱重算 catalog 后仍被独立拒绝，前后基线通过。 |

GNU 使用已有固定 Ubuntu 镜像中的实际 ELF，加入本次自有 MySQL 的网络命名空间。独立核验器检查实际编译器标记、二进制摘要、只读根、二进制/证据挂载、原 MySQL 网络与 schema、原进程输出、退出码和独立 SQL。这里的 GNU 是数据库组件联试，不称作 GNU Java TC 全链路；原 TC 12 笔在 Windows 运行。所有本次自有容器均按 owner/image 身份核验后删除，数据库目录保留。

本次共 16 项编译源码反例：八项 AST 语义，八项既有序列保护。隔离副本通过才运行故障源码，不把编译错误计为有效反例。`audit/evidence-controls.json` 另保留对 HTML 总数、记录 ID、请求字段、原执行器、RR/字面量和 COUNT(column) 拒绝证明的八项重算摘要削弱。

## 使用与复核

将原执行器交给 `RbatisMySqlPageExecutor::new(executor, request)`，把返回视图的 `page_request()` 传给原生宏；成功或明确处理错误后，通过 `into_executor()` 交还同一个执行器，继续原 prepare/提交或回滚。不要用未验证的外部 PageRequest 代替该已验证请求。取消后应按原事务毒化规则恢复，不重发业务 SQL。

原 TC 控制器为 `tools/formal-source-junit/native_rbatis_mysql.py --html-pages`，独立 verifier 为 `validate_rbatis_mysql.py`；跨平台/状态控制器为 `rbatis_html_compatibility.py`，独立 verifier 为 `validate_rbatis_html_compatibility.py`；AST 源码控制器为 `page_template_source_controls.py`。各 packet 保留完整命令、源码包/执行器副本、原始输出及摘要。兼容性 packet 的源码 ZIP 还保留其前身控制器，实际本次控制器单独保存在受 catalog 保护的 `executed-runner.py` 并与当前源码核对。

首次红色夹具的 CLI 未显式指定字符集，中文显示丢失；修正为 utf8mb4 后完成双版红色复现。首次绿色夹具的 Python 条件缩进错误产生空 SQL；改为原生宏文档式的独立 do_count 分支后，完整场景通过。两个原始失败保留并明确没有计入通过结果。

## 剩余范围

本次完成的是受支持只读语法内的这些原生宏和模板形状。复杂派生逗号分页、更多 SQL 投影/关系形状、完整自定义模板、用户插件、整个 rbatis 生态和 GNU 原 TC 全链路继续。未新增依赖，完整锁中的两个既有 RustSec 发现没有因此消失，沿用前次[依赖审查](../java-rust-http-axum/DEPENDENCY_REVIEW.md)的适用范围。完整写入器、生产安全/部署、WP05–WP07、Phase 4 和 Phase 5–7 仍开放。
