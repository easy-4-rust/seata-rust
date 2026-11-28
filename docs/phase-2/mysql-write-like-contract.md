# MySQL AT 写入 LIKE 条件增量契约

事实源：WP05 SQL/完整镜像/Undo 原子性要求及既有单表 SQL 矩阵。固定 Java `cba73e180fd8896a99df6415b859d275122feaa7` 的 Druid UPDATE/DELETE 识别器与真实 MySQL JDBC 执行作为语义对照。

UPDATE/DELETE 的 WHERE 接受 `LIKE`、`NOT LIKE`、可选单字符 `ESCAPE`，可嵌套于既有 AND/OR/NOT、比较、NULL 等有界表达式。沿用既有只读 LIKE 的标量/绑定模式与完整 token 回验、深度/参数/字节预算；不在 Rust 中重新实现字符排序规则或通配符匹配。

SET 参数仍先于 WHERE 参数；前镜像查询只接收 WHERE 切片，在同一本地事务、表元数据/会话模式与 MySQL 排序规则下锁定完整匹配集合。业务只执行一次原 SQL；更新模式列以后，后镜像仍以原主键读取，不重新求值原 LIKE。锁、原 Java Undo 格式、SHA-256、提交与补偿流程不变。

基础会话继续遵循[既有契约](mysql-foundation-contract.md)的 `NO_BACKSLASH_ESCAPES`。Java 对照须明确设置相同模式：缺省转义下，绑定反斜线模式在 Java 默认模式与该支持模式中不同，不得宣称未经配置的 Java 默认模式等价。现场同时记录两模式差异与显式 `ESCAPE '!'` 的一致性；跨模式应用须显式约定转义，完整多会话模式支持仍开放。

通过真实 MySQL 验证绑定/字面量模式、百分号/下划线、单字符和多字节 ESCAPE、大小写/重音排序规则、别名/限定列、NULL/NOT LIKE 的三值逻辑及更改原条件列。无匹配条件不会生成虚构镜像或新分支，使用同事务零变更测试单独核验。

模式函数/子查询/变量/列引用、LIKE ANY/ILIKE/REGEXP、空或多字符 ESCAPE、SET/VALUES 中的 LIKE 仍不在本次已认证语法中，完整输入明确拒绝。其他 SQL 功能继续按完整 WP05 计划交付；本增量不缩减完整计划或关闭总 Gate。

验收：先记录正式识别器缺失行为的 RED；双 Rust 1.99/1.85 的识别与受影响回归；原 Java Druid/JDBC 对照；完整已有 SQL 矩阵加本轮写入用例，分别经过原 Java TC 提交/回滚、原 Java Undo parser、独立数据库/锁/原包/校验和核验；严格 Clippy 和源码起止摘要一致。
