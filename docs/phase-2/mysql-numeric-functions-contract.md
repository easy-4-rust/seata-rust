# MySQL 数值及 NULLIF 函数增量

沿用 WP05、[标量函数契约](mysql-scalar-functions-contract.md)和原本地事务/恢复门禁，补齐业务写入的数值取整、符号及空值比较函数，不改变现有核心要求或验收标准。

- 裸、未引用且未限定的 CEIL、CEILING、FLOOR、SIGN 只接收一个参数，ROUND 接收一或两个参数，TRUNCATE、NULLIF 固定两个参数。只扩充原 SET/WHERE 的列上下文，包括已有 CASE/函数的组合；所有参数继续逐项验证，保留原占位符次序。
- 拒绝错误参数数量、命名参数、DISTINCT/ALL、OVER/FILTER、第二参数组、排序修饰、通配符、未知函数、子查询、变量及不合法的列限定。INSERT VALUES、IN 常量列表、LIKE 模式和任意读取投影不扩充。
- 表达式、节点、深度、参数和词法完整性预算保持；实际计算由 MySQL 执行，Rust 不模拟取整、负数、NULL 或类型转换。前镜像使用原谓词，后镜像按原主键，不因 SET 改变谓词而丢行。
- [MySQL 数学函数](https://dev.mysql.com/doc/refman/8.4/en/mathematical-functions.html)、[NULLIF 规则](https://dev.mysql.com/doc/refman/8.4/en/flow-control-functions.html)及[名称解析](https://dev.mysql.com/doc/refman/8.4/en/function-resolution.html)作为语义参考，接受范围仍以固定 MySQL 与原 Java 对照现场为准。NULLIF 的参数仍限原受支持表达式，不能藏入副作用函数。

验收先执行缺失行为 RED，然后验证十六个写入/删除案例、四个零匹配及二十六个语法拒绝，另在真实元数据层拒绝主键更新。两版 Rust 1.99/1.85 均须通过原 Java Druid/JDBC、原 TC 提交/补偿、精确 Undo/SHA/锁/回调核验；既有标量、CASE、选择与原 SQL 矩阵保持回归。默认有变化 COMMIT 与完整 SQL/写入器/生产门禁不因该增量放开。
