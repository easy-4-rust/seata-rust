# SeaORM 原生 insert_many 批量与分块验收

[正式契约](../../orm-batch-mysql-contract.md)；[通过包](20261129_231539_36920307/result.json)；[另一 ORM 证据](../rbatis-batches/README.md)；[共同回归与隔离反例](../rbatis-batches/20261129_231528_056ce80e/regression/result.json)。

本项直接运行原生 ORM API，观察包装只转发原 Executor/ConnectionTrait 并保存原 SQL、绑定数与原回执。保留旧三项 CRUD，新增全部生成、混合显式键、缺省可选列、六行按两行分块四项；双 Rust 1.99/1.85、提交/补偿各七项，共 28 笔原 Java TC 事务。两套合计 56 笔，固定 MySQL 8.4.13、步长 7/偏移 3，原 TC pin/JAR 不改。

每条原语句的 ID 分别为 101/115/129，最后一行 136；rbatis 原生聚合返回最后一块首 ID 129，SeaORM exec 保留各 InsertResult，exec_without_returning 仅返回计数。完整模型读取保持 >2^53 DECIMAL、二进制、中文、NULL 和含 u64::MAX 的 JSON；原生 Decimal 零文本 `0` 按独立 native_expected 核验，不伪装其零值显示 scale。独立 SQL 与原 Java Undo 的全部 DECIMAL（含零）保持 scale 4。

分块仍只有一个全局事务、一个分支及同事务持久 SHA，按原顺序有三个完整 Undo 和三个原锁组。独立检查每条日志的完整字段、各组键及唯一并集，SQL 检查 TC 真实锁行，原 Java parser 反序列化/重编码每条日志；登记/报告/决策/回调原帧和终态逐笔配对。提交保留全部批量业务，补偿恢复两条种子。

每版本另跑独立无 TC MySQL 夹具，且每条原 TC 流启动时重跑真实第二块主键重复：第一块实际影响两行但独立连接只见两条种子，第二块 MySQL performance_schema 实际记录 1062/23000，原事务毒化后无法继续业务，回滚恢复种子。全局/分支/锁/正常 Undo 为零，完整分支历史和全部 Undo（包括旧防悬挂记录）前后数量相同。预处理事件 SQL_TEXT 可空，错误证据取该独占夹具清空历史后的实际错误码，不按 SQL 文本猜测。

各版本工作区 912 passed / 428 ignored；新增两项 ignored 是本包实际执行的真实本地夹具，不能把忽略数算成通过。MySQL/datasource/两 ORM 四包严格 Clippy 及默认 ORM 功能通过。隔离 D 盘副本只把两 ORM 的生产回执映射改成原 ID+1，双版本四次均在同一真实夹具运行时因“original batch statement receipt”失败；不是编译失败或模拟数据库成功。原生产源码起止摘要不变，原 lock 复制保留，副本最终 lock 单独保存。

保留本目录早期失败包：1.85 Clippy 的测试字符串构造、原生零值显示假设、预处理错误文本过滤、旧防悬挂历史计数、单语句锁解析器和共用客户端 helper 的工作区编译失败。后两类 native collector 虽通过，但 independent-audit 或 regression 明确失败，均不计作最终验收通过。原共用 helper 已逐字恢复，离线批量分类器独立于真实数据库观察器。所有已启动的自有夹具已停止，数据和原始输出保留。

重跑 `native_seaorm_borrowed.py --batches`；独立核验 `validate_seaorm_borrowed.py <通过包> --full`；共同回归 `orm_batch_regression.py --rbatis <rbatis通过包> --seaorm <SeaORM通过包>`。历史包按其 source 快照解释。正常默认有变化 COMMIT 仍关闭；本项不改变公开 API、依赖、迁移或 Java Undo 格式。完整插件/分页/类型/关联/迁移、全部批量 API、生产部署和 Phase 5–7 继续开放。
