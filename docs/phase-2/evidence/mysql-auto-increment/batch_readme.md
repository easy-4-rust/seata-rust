# 批量自增主键的真实 RR 发现验收

[正式契约](../../../phase-2/mysql-auto-increment-contract.md#批量生成键增量)；[通过包](20261129_221312_3a579d07/result.json)。

正式执行器新增 2–1024 行的全部生成及混合显式/生成主键 VALUES。原 SQL 只执行一次，保留原回执；执行前固定同一 RR 普通读视图，执行后以原首 ID 为下界读取实际键，并合并已赋值显式键。没有 MAX、步长、连续编号或后续 LAST_INSERT_ID 推算。1025 条探测、原行数/实际键数/首键及完整锁定镜像全部一致才生成原格式 Undo；歧义沿既有毒化/回滚路径失败关闭。单行、显式批量、NO_AUTO_VALUE_ON_ZERO 与旧 Java Undo 语义保持。

原 13 个接受用例全部保留，新增 13 个（含原两项多行拒绝升级），当前 26 接受、1 个真实元数据复合自增拒绝。双 Rust 1.99/1.85、提交和补偿共 104 笔真实原 Java TC 全局事务通过；固定 MySQL 步长 7/偏移 3。覆盖缺省/NULL/零、低显式键、跳跃高键、显式零保持、signed/超 i64 unsigned、1024 行边界以及原单行 UPDATE/DELETE 与零键补偿。复合拒绝仍在实际业务写计数变化前发生；双向自增属性 DDL 快照拒绝也重新执行。

空表及有旧行表均在原业务 INSERT 返回、实际键查询 PREPARE 发送前扣住完整原包，再由独立连接真实插入并提交高键。共八个 TC 现场屏障确认原包哈希原样转发一次；外部行不进 Undo 或 TC 锁，回滚后外部行仍保留。独立 MySQL 无 TC 夹具另外执行双版本四个空/非空快照场景。原 Java parser 重读全部 104 份 Undo；独立 SQL 检查原业务回执、业务/Undo/SHA/见证原子结果、精确锁、原登记/报告/回调及最终状态。

[初始 RED](20261129_220438_3bd1ac00/result.json)真实复现旧执行器拒绝多行生成主键；[夹具类型失败](20261129_221145_77760500/result.json)保留 COUNT(*) 被错误按 u64 解码的原日志。后者仅修正测试到 i64，没有删除并发场景或放宽生产检查。两轮均不计作通过。

双版本工作区各 912 passed / 426 ignored，MySQL/datasource/SeaORM/rbatis 四包严格 Clippy、格式检查通过。新增忽略项是本包已实际执行的独立 MySQL 快照夹具。隔离副本只将发现键普通读改为 FOR UPDATE 当前读，在相同真实 MySQL 并发夹具中，两版本均以“generated INSERT row ownership is ambiguous”实际失败；独立查询确认外部行保留，生产源码起止摘要不变。

重跑 `native_auto_increment.py`；独立核验 `validate_auto_increment.py <通过包> --full`；全回归与隔离反例 `batch_auto_increment_regression.py --evidence <通过包>`。历史包使用对应提交源码。正式默认业务 COMMIT、完整 ORM/SQL/写入器与生产总门禁、WP07 和 Phase 5–7 继续开放。本项没有声称原 Java RM 的所有批量实现、全部 ORM 批量 API 或所有生产拓扑已经验收。
