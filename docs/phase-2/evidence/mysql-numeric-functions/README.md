# MySQL 数值与 NULLIF 表达式验收

对应[数值函数契约](../../mysql-numeric-functions-contract.md)，实现提交 `816e2eedba8573dbec6d45c2ed94590e79fc1f7d`。新增 CEIL/CEILING、FLOOR、SIGN、ROUND、TRUNCATE、NULLIF 的有界 SET/WHERE 支持；原事务、镜像、Undo/SHA、全局锁及恢复路径保持。

## 行为与边界

CEIL/CEILING/FLOOR/SIGN 固定一个参数，ROUND 一或两个，TRUNCATE/NULLIF 固定两个。参数复用原表达式校验，按原顺序计数，不能把变量、子查询、未知函数或错误限定藏在嵌套参数中。CEIL/FLOOR 在上游解析器中有独立 AST，仅放行无日期/scale 修饰的单参数形状。INSERT/IN/LIKE 的常量上下文、任意投影、主键更新和既有预算边界继续保持。

原 MySQL 负责计算与类型语义，Rust 不自行求值；WHERE 被 SET 改变后仍以原主键集合读取后镜像。语义参考见契约中的 MySQL 官方链接，实际结果以固定原 Java Druid/JDBC 和 MySQL 现场为准。

## 实际验证

| 证据 | 结果 |
|---|---|
| `audit/red.stdout` | 旧实现的两项正向/预算测试实际因函数未支持而失败；原拒绝测试通过。 |
| `audit/green.stdout`、`audit/green2.stdout` | 仅补函数白名单后独立 CEIL/FLOOR AST 路径仍失败；补齐严格形状后，三项测试通过。 |
| `20261130_130252_09b2b7f5` | 十六项原 Java Druid/JDBC 对照通过；两版 Rust × 两个方向共 64 笔原 TC 全局事务，原 Undo parser、精确行值/SHA/锁、原分支报告/回调、终态及补偿通过独立核对。另验证四项零匹配、二十六项语法拒绝及实际主键更新拒绝。 |
| `source-controls_20261130_130435_cd356e6b` | 两版隔离基线各三项通过，八个实际编译的故障程序在目标运行断言失败。覆盖移除 ROUND、放宽参数数量、接受非法 CEIL/FLOOR 形状及跳过参数校验。 |
| `gnu_20261130_130857_72f72cbd` | 两版 GNU ELF 在固定 Ubuntu 隔离容器中各通过数值三项、旧标量三项、CASE 四项及选择四项，共 28 项。只读根目录、无网络、只读二进制、256MiB/64 PID 预算；无数据库事务。 |
| `audit/evidence-controls.json` | 八项重算目录摘要后的证据篡改被拒绝，原包前后验证仍通过。覆盖版本、Java 对照、分支、原子见证、TC 状态、回调及恢复摘要。 |
| `audit/validation.json` | 完整默认工作区各 941 passed / 0 failed / 281 ignored；Windows/GNU 两版四包全目标严格 Clippy 通过。十六个源码/证据反例分别计数，不作为十六笔业务事务。 |

完整工作区的忽略测试没有随默认命令执行；新增真实数据库入口由本次原 TC 运行器单独执行。GNU 的 28 项为分类/准入测试，不计为 GNU 原 TC 或数据库联试。源码、原始输出、二进制摘要、实际容器状态、验证器及重放脚本分别保留；自有容器删除前核对 owner/镜像，交付审计再次确认本次 owner 无容器残留，数据库和故障二进制保留在 E 盘。

## 重放

```powershell
python -B tools/formal-source-junit/native_sql_matrix.py --numeric-functions
python -B tools/formal-source-junit/validate_native_sql_matrix.py docs/phase-2/evidence/mysql-numeric-functions/20261130_130252_09b2b7f5 --full
python -B tools/formal-source-junit/numeric_function_source_controls.py
python -B tools/formal-source-junit/numeric_function_evidence_controls.py docs/phase-2/evidence/mysql-numeric-functions/20261130_130252_09b2b7f5 E:/codex-builds/numeric-controls-new
```

第一条生成新现场，验证器应使用实际新输出目录；旧包验证要求工作源码与快照一致。最后一条的 scratch 必须不存在，不删除旧证据。GNU 构建/容器执行和完整工作区命令保留在相应证据子目录，依赖已有已验证工具链，不安装组件。

未新增依赖、放开默认有变化 COMMIT 或改写 Java Undo 格式。完整函数/SQL、全部写入器准入、生产部署与长期负载、完整 WP05–07 和 Phase 0–7 继续开放，既有依赖审计风险不因本增量关闭。
