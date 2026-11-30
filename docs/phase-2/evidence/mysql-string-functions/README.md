# MySQL 字符串函数验收

对应[字符串函数契约](../../mysql-string-functions-contract.md)及既有 WP05。生产改动仅扩充原标量函数的名称/参数准入；MySQL 执行计算，原事务、镜像、锁、Undo/SHA 与恢复流程保持。

支持 LOWER、UPPER、LENGTH、CHAR_LENGTH、CHARACTER_LENGTH、LTRIM、RTRIM、REVERSE（各一个参数），REPLACE（三个），CONCAT（1–16 个），CONCAT_WS（2–16 个）。仅在原 SET/WHERE 列表达式上下文生效；每个参数仍完整验证，原修饰语、限定名、嵌套副作用、预算与主键保护保持。没有扩充 INSERT/IN/LIKE 常量上下文或任意读取投影。

| 实际证据 | 结果 |
|---|---|
| `audit/red.stdout` / `green.stdout` | 旧实现两个正向/预算测试因函数未支持失败；拒绝测试通过。实现后新三项通过。 |
| `20261130_144031_2f421f79` | 原 Java Druid/JDBC 十六项实际语句对照、四项零匹配；两版 Rust × 提交/回滚，共 64 笔原 TC 全局事务。逐笔核对原 Java Undo parser、前后镜像、原子 SHA/见证、原锁、报告、回调与终态；另二十六项语法拒绝及真实元数据主键更新拒绝。 |
| `source-controls_20261130_143907_223f6a5f` | 两版隔离基线各三项通过；移除 CONCAT、放宽 REPLACE 参数、放宽 CONCAT 上限、跳过参数验证的八个实际编译程序均在目标测试运行断言失败。 |
| `gnu_20261130_144111_65baffa6` | 两版 GNU ELF 的新字符串三项及原数值/标量/CASE/选择规则，在固定 Ubuntu 隔离容器共 34 项通过；10 个测试程序，无数据库事务。 |
| `audit/evidence-controls.json` | 八项重算目录摘要后的证据削弱全部拒绝，原包前后基线均通过；覆盖版本、Java 对照、分支、原子见证、TC 状态、回调及恢复摘要。 |
| `audit/validation.json` | Windows 完整默认工作区各 949 passed / 0 failed / 282 ignored；两版 Windows/GNU 的四个受影响 crate 全目标全功能严格 Clippy 通过。自有容器按 owner 再次确认无残留。 |

`20261130_143825_ed7ce922` 是未通过的首次现场：Rust/Java 实际值为 `one-海`，mysql CLI 默认结果字符集输出 `one-?`。运行器因独立观察不一致拒绝。随后显式指定观察器 utf8mb4 并完成正式矩阵；失败现场、旧执行输入、原始输出保留，不计入 64 笔通过事务。

复现：

```powershell
python -B tools/formal-source-junit/native_sql_matrix.py --string-functions
python -B tools/formal-source-junit/validate_native_sql_matrix.py docs/phase-2/evidence/mysql-string-functions/20261130_144031_2f421f79 --full
python -B tools/formal-source-junit/string_function_source_controls.py
python -B tools/formal-source-junit/string_function_evidence_controls.py docs/phase-2/evidence/mysql-string-functions/20261130_144031_2f421f79 E:/codex-builds/string-controls-new
```

GNU 测试、完整回归脚本、实际编译产物路径/摘要及原始输出单独保留。源码/证据反例不是业务事务；默认命令忽略的 282 项没有据此宣称执行。原 TC/数据库联试为 Windows 客户端现场，GNU 34 项不计为 GNU 数据库联试。E 盘数据库与故障二进制保留，自有进程及容器已清理。

未新增依赖或修改 Java Undo 格式，未打开默认有变化 COMMIT。完整 SQL、外部写入器协作/权限/生产部署、WP05–07 与后续阶段仍未完成；不能据此次函数增量关闭这些门禁。
