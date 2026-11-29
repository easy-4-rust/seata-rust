# UPDATE/DELETE 原排序与限行

规格事实源：[排序限行契约](../../mysql-dml-selection-contract.md)与[WP05 实施契约](../../wp05-mysql-at-plan.md)。这是完整 SQL 迁移中的明确增量，不关闭全部 Java SQL/源测试、写入器或生产门禁。

最终现场：[20261130_010420_4e281f21](20261130_010420_4e281f21/result.json)，[回归结果](20261130_010420_4e281f21/regression/result.json)。固定原 Java TC、MySQL 8.4.13、Rust 1.99.0/1.85.0、提交/补偿共 **64 笔原全局事务**。原 Java Druid 的 `ParametersHolder` 实际构建 WHERE/ORDER/LIMIT 选择，原 Connector/J 核对每例实际选中主键、影响行数、业务结果和回滚；原 Jackson Undo parser 重读每份原子 Undo。

支持单表真实列 ASC/DESC、现有别名及限定列、0–1024 整数或原绑定 LIMIT。绑定顺序保留 SET→WHERE→LIMIT。带 LIMIT 的排序必须覆盖完整实际主键，避免不同计划从并列行中选出不同集合；不会为业务 SQL 偷加主键排序。无 LIMIT 仍使用既有 1025 行预算探测。位置排序、排序表达式/函数、OFFSET/逗号分页、额外锁语法、非整数/超限/负数绑定及不完整主键排序均拒绝。

```sql
UPDATE accounts
SET balance = ?
WHERE balance > ?
ORDER BY balance DESC, id ASC
LIMIT ?;
```

这里假定 `id` 是完整主键。前镜像长度预检与数据读取使用原 ORDER/LIMIT；原业务 SQL 执行一次；后镜像按选中主键读取并按原身份序对齐。既有 Undo 身份校验保持。

```mermaid
flowchart LR
    A[原 SQL 与原参数] --> B[头部和尾部 AST 保真检查]
    B --> C[真实列与完整主键全序]
    C --> D[原排序限行的前镜像与行锁]
    D --> E[原业务 SQL 执行一次]
    E --> F[按原主键读取并对齐后镜像]
    F --> G[原子 Undo SHA 与原 TC 回调]
```

验证内容：

- 16 项原 Java/Rust 对照覆盖升降序、非主键排序加主键、修改排序列、NULL、别名、无 WHERE、三段绑定、无 LIMIT、上限 1024、UPDATE/DELETE；四项零匹配/LIMIT=0 不产生虚构 Undo。精确锁集合、原 SQL 结果、Java Undo 语义、原 SHA/见证和最终终态分别审核。
- [独立组件现场](../mysql-dml-selection-component/20261130_010405_7d565793/result.json)另覆盖并列值、复合主键、合法 `a.order`/`a.limit` 限定列、六项实际执行拒绝及全部本地回滚。该组件只有内存 Undo/本地事务，不冒充 TC 或持久摘要证明。
- [排序源码反例](../mysql-dml-selection-mutant/20261130_010526_b96400f7/result.json)将镜像排序改为主键升序，原业务 SQL 不变。两版本实际影响行数仍为 2，但镜像主键为 `[1,2]` 而应为 `[4,3]`，真实测试拒绝。
- [限行源码反例](../mysql-dml-selection-limit-mutant/20261130_010526_f4f1eb8f/result.json)丢弃镜像 LIMIT，破坏原绑定对应关系，两版本实际触发 `affected business rows require Undo image` 保护；未将其虚构成返回了可比较的错误主键。四个反例均在 D 盘独立完整工作区、原 Cargo.lock 与独立 target 真正构建并执行，正式源码未被修改。
- 两版本各 **921 passed / 430 ignored**；本项真实忽略测试另由现场运行器显式执行。受影响 AT/MySQL/client/rbatis/SeaORM、正常宿主的严格检查、默认构建及正常宿主不启用实验 COMMIT 的功能树检查见回归包。

首次真实组件失败[已保留](../mysql-dml-selection-component/20261130_004333_b065c45d/result.json)：降序前镜像与默认升序后镜像不满足已有成对身份序，随后按选中原主键对齐后镜像。首轮 64 笔现场亦保留；提交前进一步用真实 RED 发现限定关键字列被误拆分，修正点号后的词法识别并重跑全部矩阵，最终以本页列出的现场为准。原接受 RED、内建项拒绝 RED、限定列 RED 及限定列失败时的测试/实现字节均在最终回归包中。

旧调用无选择尾部时保持既有 SQL 路径；没有数据库迁移、Java Undo 格式或旧记录布局变化。正常宿主的业务阶段一 COMMIT 仍由既有功能门禁控制。LIMIT 无排序/非全序、通用排序表达式、JOIN/子查询/UPSERT、完整 ORM/SQL、全体写入器、生产并发容量/Linux 与 Phase 5–7 均未因此关闭。
