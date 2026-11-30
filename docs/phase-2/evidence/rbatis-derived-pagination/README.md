# 单层派生 COUNT 的 MySQL 逗号分页

对应 [rbatis 契约](../../rbatis-mysql-contract.md)的单层派生统计增量。产品源提交 `3146474c0`。这次补齐已登记的内层逗号分页形状，完整计划没有完成。

## 行为

显式模板计划现在支持 `COUNT(1) FROM (SELECT ... LIMIT offset,count) AS alias` 及对应 COUNT(*)。统计保持内层 LIMIT/OFFSET，因此计数对象是用户指定的派生结果集；不会把这种计数误改为整个表的总数。两个分页占位符按 MySQL 的 offset→count 原序接收，再按规范 SQL 的 count→offset 等价重排，先验证原预算。

内层词法匹配只在单层派生查询的实际括号深度发生，并与原 AST 的分页表达式逐 token 核对；重排后再次验证完整 AST。字符串与引用标识符中的 LIMIT、逗号、括号不参与匹配。原普通 COUNT API、外层过滤、进一步嵌套、跨表和不支持函数的边界保持。

## 实际验证

| 证据 | 结果 |
| --- | --- |
| `audit/red.stdout` | 两项新增核心测试在旧实现上实际失败，原因为 `page template token fidelity`；修改后九项模板测试通过。 |
| `core-controls_20261130_122128_e8931c2e` | 两版基线各九项通过，十个实际编译的故障程序在原目标断言失败；新增反例特意遗漏内层参数换序。 |
| `20261130_122026_b88f2728` | 双 Rust × 提交/补偿 × INSERT/UPDATE/DELETE，共 12 笔固定原 Java TC 事务。四种模板在原未提交事务中共调用 48 次；新增派生 COUNT 保持一行内层窗口和正确末行 ID，随后交还同一个执行器，原 Undo/SHA、锁、Java parser、回调和最终物理数据通过独立 verifier。 |
| `compatibility_20261130_122222_5db4625e` | Windows 原工作区、隔离基线、GNU 数据库测试各十次通过。新增派生入口检查不同 offset/count、中文/NULL、空页、无匹配、无统计及外部第四行提交后的原 RR 快照；独立 SQL 确认两张夹具表各四行。八项既有状态/预算/插件故障源码再次被目标运行断言拒绝。 |
| `sdk_20261130_122722_9fc87d4c` | 两次导出 ZIP 相同，搬迁后两版默认/Axum 四种配置实际构建运行，原生执行器类型/上下文及新源码 blobs 核验通过。SDK 现场没有执行数据库事务。 |
| `audit/validation.json` | 两版完整默认工作区各 937 passed、0 failed、281 ignored。指定数据库入口另行实际执行；ignored 不计为默认通过项。Windows 受影响 crate 严格 all-targets/all-features、GNU default all-targets 检查和导出器十项测试通过。八项派生总数、记录、参数、原事务和物理结果证据削弱，重算 catalog 后仍被独立拒绝，前后基线通过。 |

GNU 使用实际 ELF、已有固定 Ubuntu 镜像及本次自有 MySQL 网络命名空间。独立 verifier 核验编译器标记、二进制摘要、只读根、挂载、schema、网络、原生输出和退出码。原 TC 12 笔在 Windows 运行，不把本地 GNU 数据库测试称作 GNU 原 TC 联试。自有容器经 owner/image 核验后删除，数据库目录保留；本次原 TC 的新工作目录位于 E 盘，原 D 盘现场没有移动或删除。

## 复核与剩余工作

原 TC 入口为 `tools/formal-source-junit/native_rbatis_mysql.py --derived-pages`，原独立 verifier 为 `validate_rbatis_mysql.py`。组件控制器为 `rbatis_derived_compatibility.py`，独立 verifier 为 `validate_rbatis_derived_compatibility.py`；核心源码反例为 `derived_page_source_controls.py`。审计、回归和搬迁 SDK 的最终结果见 `audit/validation.json`。

本增量没有新增依赖，没有放开默认有变化 COMMIT，也没有改 Java Undo 或 SHA 持久化格式。完整自定义 SQL/模板、用户插件、GNU 原 TC、完整写入器与生产安全/部署、WP05–WP07、Phase 4 和 Phase 5–7 继续；完整锁中的既有安全发现仍保持原审查状态。
