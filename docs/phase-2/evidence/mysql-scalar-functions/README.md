# MySQL 有界标量函数验收

[正式契约](../../../phase-2/mysql-scalar-functions-contract.md)；[新增函数现场](20261129_204033_cb0ab6cc/)；[原 48 项矩阵回归](../write-like-full-matrix/20261129_204251_1818b65d/)。

正式共同表达式验证器新增裸、未限定/引用的 ABS（1 参数）、IFNULL（2 参数）及 COALESCE（2–16 参数）。仅扩充 SET/单表 WHERE 的列上下文，参数递归复用原深度与绑定预算。参数表达式、别名、原 SQL、SET/WHERE 切片及镜像机制不变；计算仍由 MySQL 执行。DISTINCT/ALL、窗口/过滤/排序等修饰、命名/通配符参数、UDF/schema/引用函数名、子查询/变量及未知函数拒绝。INSERT VALUES、IN 列表和 LIKE 模式的常量上下文不放宽，读取不增加任意函数投影。

双 Rust 先实际执行缺失功能 RED（1 passed / 2 failed），实现后通过。最终源码的隔离副本只移除函数准入分支，两版本同一测试再次实际失败（1 passed / 2 failed），生产源码未变异，副本及工具链目标目录独立。深度、1024 个参数上界、NULL/零、嵌套、合法别名/未知限定、原 WHERE 失效和参数顺序均有验证。

新增矩阵含 16 个业务场景、26 个语法拒绝、1 个元数据 PK 更新拒绝、4 个无匹配场景。双版本提交/补偿共 64 笔真实原 Java TC 全局事务。固定原 Java Druid/JDBC 对全部 16 种语句的真实结果和本地回滚作对照，64 次原影响行计数与 Rust 一致。独立 SQL 核对业务、原 Undo 字节及 SHA-256、阶段一见证、精确 TC 分支/锁、最终控制终态和回滚围栏；原 Java JacksonUndoLogParser 重读完整前后镜像；原登记、报告、结束和回调帧逐对核验。

原 48 项矩阵另完成双版本、提交/回滚的 192 笔真实全局事务，包括原 20 种写入 LIKE、别名和其余已认证语法；ABS 从原“任意函数拒绝”示例移入新白名单矩阵，原拒绝位置改为 SLEEP。两包共 256 笔事务，不把分类通过等同于端到端执行。新增包的 result.scope 沿用通用矩阵运行器标签；精确执行范围以 matrix_kind=scalar_functions、16 项资产和 64 笔观察为准，LIKE 回归属于另一个 192 笔包。

双版本全工作区各 899 passed / 424 ignored，五个受影响包严格 Clippy、格式检查通过。固定 SQL 模式保留 NO_BACKSLASH_ESCAPES，不借函数扩充改变已有语义。MySQL 函数名解析边界依据正式契约链接的 8.4 文档，并以实际 JDBC 结果为准。

运行 `python -B tools/formal-source-junit/native_sql_matrix.py --scalar-functions`；原矩阵运行同一脚本而不带该标志；两包用 `validate_native_sql_matrix.py <包路径> --full` 独立核验；`scalar_function_regression.py --evidence <新增包> --original-matrix <原矩阵包>` 执行回归及隔离反例。历史包需使用对应提交源码。

仅闭合三种函数的有界增量。其余函数、完整 SQL/全部写入器、公开 changed-COMMIT 生产门禁、完整 WP05/WP07 和 Phase 5–7 仍开放。
