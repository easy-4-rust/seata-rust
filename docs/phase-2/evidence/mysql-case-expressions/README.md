# MySQL 有界 CASE 表达式验收

[正式契约](../../../phase-2/mysql-case-expression-contract.md)；[现场证据包](20261129_210723_78e80340/)。

正式列表达式验证器新增简单 CASE 与搜索 CASE，每个 1–16 个 WHEN/THEN 对、可选 ELSE。按原语句顺序依次核验 operand、WHEN/THEN 对和 ELSE，复用深度/参数与原 SQL 预算；所有分支均校验，包括未命中的分支。搜索条件支持既有有界谓词/LIKE，结果仍为原标量路径，允许安全嵌套和三种已认证函数。INSERT、IN 列表、LIKE 模式的常量上下文及任意投影不放宽。

双 Rust 1.99/1.85 各执行 16 个业务场景的提交与补偿，共 64 笔真实原 Java TC 全局事务。覆盖交错绑定、多行分支、简单 CASE 的 NULL 不相等、搜索 IS NULL、省略 ELSE 产生 NULL、嵌套、ABS/IFNULL/COALESCE、LIKE 搜索条件、别名、16 分支及原 WHERE 在更新后失效。26 项语法拒绝、1 项元数据 PK 拒绝及 4 项无匹配通过；无匹配不生成 Undo。

原 Java Druid 与 Connector/J 实际执行同一 16 项并本地回滚，64 次影响行数与 Rust 一致。独立 SQL 核对业务、原 Undo 字节和原子 SHA-256、阶段一见证、TC 分支/精确锁、最终控制终态及回滚围栏；原 Java parser 重读全部镜像，原登记/报告/结束/回调逐帧配对。函数及 CASE 由 MySQL 求值，Rust 不另造分支语义。

初始 RED 记录支持行为缺失；其中参数边界夹具先碰到旧 SQL 运算符上限，随后改用一个 CASE 加有界 COALESCE 的混合语句验证 1024 参数，没有放宽原预算。最终源码的隔离副本仅移除 CASE 准入，两版本相同四项测试实际失败（1 passed / 3 failed），以修正后的夹具确认目标缺失，未修改生产源码。

双版本全工作区各 904 passed / 424 ignored，五包严格 Clippy 与格式检查通过。原 48 项矩阵和三函数矩阵在当前工作区分类回归；此前的 256 笔原 TC 端到端记录属于上一提交，本包没有把它们算作本次重新执行。

运行 `python -B tools/formal-source-junit/native_sql_matrix.py --case-expressions`；独立核验 `validate_native_sql_matrix.py <包路径> --full`；回归/隔离反例 `scalar_function_regression.py --evidence <包路径>`。历史包需使用对应提交源码。完整 SQL/写入器、公开 changed-COMMIT、WP05/WP07 和 Phase 5–7 仍开放。
