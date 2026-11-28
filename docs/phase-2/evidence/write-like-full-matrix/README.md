# 写入 LIKE 与完整当前 SQL 矩阵

权威现场：[20261128_213119_3a5998cb](20261128_213119_3a5998cb/result.json)，对应[写入增量契约](../../mysql-write-like-contract.md)及原 WP05 要求。

原 28 项 SQL 保留，并新增 20 项 UPDATE/DELETE LIKE/NOT LIKE；完整矩阵为 48 项接受、36 项语法拒绝、1 项元数据执行拒绝及 7 项零匹配。新用例覆盖绑定起点、别名、百分号/下划线、单字符/多字节 ESCAPE、大小写/重音排序规则、NULL 三值逻辑及更改原条件列。

原 Java Druid 与原 Connector/J 在同一自有 MySQL 上实际识别/执行 20 项、执行 7 项零匹配，逐项结果及 JDBC rollback 恢复原值通过。保留原类加载来源和依赖摘要，不以自行实现的匹配器替代 Java/MySQL 语义。

Rust 1.99/1.85 × 提交/回滚各运行完整 48 项，共 **192 笔原 Java TC 全局事务**，其中新增 LIKE 80 笔逐项对照原 Java 的影响行数。每组另运行 7 项零匹配，确认零影响行/零内存 Undo/原业务行不变。独立 SQL、TC 行、精确锁键、原 Java Undo parser、原子 SHA-256、二阶段原包、终态历史及最终业务行均验证通过。

双版本全工作区各 **873 passed / 421 ignored**，AT/MySQL/SeaORM/rbatis/client 五包严格 all-target/all-feature Clippy 通过。实际实施前 RED 在两个版本均为 2 passed / 1 failed，失败明确来自正式识别器拒绝写入 LIKE；保留原生产基线提交、测试源码、日志和 SHA。当前生产实现共用原有有界谓词检查，不扩大 SET/VALUES 的语法准入。

冻结源码起止摘要一致。最终 5391 个成员的 catalog SHA-256 为 `fbd1dbfed2e032733ce943b294d7aa092d4ff0d7a3ee4d08a1ec872fdb29c611`。

复验：`python -B tools/formal-source-junit/write_like_regression.py docs/phase-2/evidence/write-like-full-matrix/20261128_213119_3a5998cb --verify-only`。完整现场重跑用 `native_sql_matrix.py`，之后运行 `write_like_regression.py <packet>`。

基础会话保持既有 NO_BACKSLASH_ESCAPES；Java 参考执行显式对齐同模式。原 Java 默认模式与支持模式的绑定反斜线 LIKE 探针分别为 [1,1] 与 [0,1]（第二项为显式 ESCAPE）；差异被记录，不宣称未经配置的 Java 默认模式等价。

此项补齐写入 LIKE；模式函数/列引用、ORDER/LIMIT、JOIN、完整 SQL 与全部写入器、WP05/WP07 生产总 Gate 和后续 Phase 5–7 继续开放。有变化 COMMIT 仍需显式 experimental feature。
