# MySQL 有界字符串函数增量

规格事实源为 WP05 与既有标量函数契约；本增量补齐业务 SET/WHERE 的字符串处理，不改变原 TC、锁覆盖、写入器准入或默认有变化 COMMIT 门禁。

- 裸、未引用、未限定且大小写不敏感的 LOWER、UPPER、LENGTH、CHAR_LENGTH、CHARACTER_LENGTH、LTRIM、RTRIM、REVERSE 固定一个参数，REPLACE 固定三个，CONCAT 为 1–16 个，CONCAT_WS 为 2–16 个。
- 每个参数都继续走原表达式、列限定、深度、节点及全句参数预算；保留未求值/NULL 参数的原次序。拒绝命名参数、DISTINCT/ALL、FILTER/OVER、排序/第二参数组、通配符、子查询、变量、未知函数和 schema/UDF 调用。
- 不扩充 INSERT VALUES、IN 常量列表、LIKE 模式或任意投影。函数由实际 MySQL 求值；字符/字节长度、大小写/排序规则、NULL、拼接、空白修剪、替换与 Unicode 反转须以原 Java Druid/JDBC、固定数据库现场核对，Rust 不模拟语义。
- 前镜像保留原谓词，后镜像按原主键定位。SET 改变 WHERE 依据时仍需完整镜像、原 Undo/SHA/见证同事务提交；主键更新继续由真实元数据拒绝。

验收：先复现旧实现不支持；十六项真实语句、四项零匹配、二十六项语法拒绝和一项真实主键更新拒绝。双 Rust 1.99/1.85 与原 Java TC 均覆盖提交/补偿、原 Java Undo parser、精确行值/SHA/锁/回调及终态；旧 SQL 矩阵保持回归。完整 SQL、写入器和生产门禁继续开放。

语义参考：[MySQL 字符串函数](https://dev.mysql.com/doc/refman/8.4/en/string-functions.html)与[函数名称解析](https://dev.mysql.com/doc/refman/8.4/en/function-resolution.html)，实际范围以固定现场证据为准。
