# 单表 DML 排序与限行增量

事实源：既有 WP05 MySQL AT 实施契约与原架构完整 SQL 迁移要求。此项扩充原明确拒绝矩阵，不豁免完整 SQL、所有写入器、生产门禁或后续阶段。

1. 对齐固定 Java `cba73e180fd8896a99df6415b859d275122feaa7` 的 `UpdateExecutor#buildBeforeImageSQL`、`DeleteExecutor#buildBeforeImageSQL` 和 `BaseTransactionalExecutor#buildOrderCondition/buildLimitCondition`：单表 UPDATE/DELETE 可保留列排序和 LIMIT，原 SQL 只执行一次；after image 仍按已选中的原主键读取。
2. 支持 1–16 个真实本表列排序、ASC/DESC/缺省方向、现有别名与限定列，以及 0–1024 的十进制整数或单个原生 `?` LIMIT。列不可重复，拒绝位置序号、表达式/函数、NULLS/FILL/INTERPOLATE、OFFSET/逗号分页、FETCH、锁后缀和其他额外语法。没有 LIMIT 时沿既有 1025 探测上限；LIMIT 参数按 SET、WHERE、LIMIT 的原顺序计数和绑定。
3. LIMIT 必须显式排序，且实际元数据检查要求排序包含完整主键；不为原业务 SQL 添加不存在的主键 tie-breaker。非全序排序可能使 SELECT 前镜像与 UPDATE/DELETE 选择不同并列行，因此在业务执行前拒绝。没有 LIMIT 的排序仅决定执行顺序，不改变全体选行预算。未知排序列、主键赋值、错误类型/负数/越界 LIMIT 在原业务执行前拒绝；仅接受整数值，不把文本/小数/NULL 强制转换。
4. 所有原 SQL 的词法预算、唯一语句、token 保真、限定名、元数据与当前约束、完整行长度和行数预算、同事务行锁、Undo/摘要/锁键/原回调门槛保留。上游解析器缺少 UPDATE 尾部时，仅在顶层 ORDER/LIMIT 处分离原有界 tokens；头部仍经原 DML AST 检查，尾部经同版 Query AST 独立检查与 token 保真，不手写业务表达式解析器、不升级或安装工具。
5. 前镜像长度预检与实际读取使用相同原排序/原 LIMIT 绑定；不能用默认主键升序或固定 LIMIT 覆盖原选择。原业务 SQL 不改写；LIMIT=0/零匹配不产生虚构 Undo。RR/MDL、行长/行数预算、别名和 after image 仍沿共用事务实现。
6. 实施先留下真实接受用例 RED，再验证识别/参数/恶意尾部/默认兼容与数据库预算。真实 MySQL 与原 Java Druid/JDBC 对照须覆盖升降序、非主键排序加完整主键、绑定 LIMIT、无 WHERE、WHERE/SET 参数、LIMIT=0、复合主键、并列值、UPDATE 修改排序列、DELETE 与真实补偿；核对每例选中主键、原前后镜像、锁、Undo SHA 和同分支最终结果。移除生产排序或限行的真实源码副本必须被现场拒绝。
7. 双 Rust 1.99.0 / 1.85.0 执行受影响回归与严格检查。规格任务仅在真实验证后标记完成，未执行项目和非全序/完整 SQL 等剩余范围如实保留。
