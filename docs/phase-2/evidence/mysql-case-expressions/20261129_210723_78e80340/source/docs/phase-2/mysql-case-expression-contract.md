# MySQL 有界 CASE 表达式

规格事实源为 WP05 与架构 §9.3，延续标量函数、单表镜像和原事务契约。本轮扩充 SET/WHERE 列上下文的简单 CASE 与搜索 CASE，不关闭完整 SQL 或生产准入门禁。

1. 接收 `CASE operand WHEN value THEN result ... ELSE result END` 与 `CASE WHEN predicate THEN result ... END`。每个 CASE 必须有 1–16 个 WHEN/THEN 对；ELSE 可省略，实际 NULL、比较与类型规则交由 MySQL，不在 Rust 求值。
2. 按原 SQL 顺序核验并计数：operand、WHEN1、THEN1、WHEN2、THEN2……ELSE。SET/WHERE 参数切分继续使用原累积计数，不能先遍历全部 WHEN 再遍历 THEN。
3. 搜索条件复用当前有界谓词（含原 LIKE）；operand、简单 WHEN 值、THEN/ELSE 结果复用标量路径。支持安全嵌套及既有 ABS/IFNULL/COALESCE。所有分支均校验，包括 MySQL 不会求值的分支；变量、未知函数、子查询和错误列限定不能藏在未命中分支中。
4. 深度 32、全语句 1024 参数、原 SQL 字节和词法完整性预算保持生效。INSERT VALUES、IN 列表及 LIKE 模式的常量上下文和任意投影不在该增量范围。主键更新仍由原元数据门禁拒绝。
5. WHERE 中 CASE 引用的列被 SET 改写后，后镜像仍按前镜像主键集合读取，不重新执行原谓词定位。业务、原 Java Undo、SHA-256、阶段一见证、锁、TC 回调与补偿/恢复继续复用正式实现。

验收先执行缺失行为 RED，再覆盖简单/搜索 CASE、NULL 区别、省略 ELSE、嵌套、函数组合、LIKE 条件、合法别名、绑定顺序、改变原 WHERE、无匹配及拒绝/预算矩阵。双 Rust 1.99/1.85 通过原 Java Druid/JDBC 对照、原 TC 提交/补偿与原 Undo parser；全工作区回归、原矩阵分类和有界函数测试继续执行。
