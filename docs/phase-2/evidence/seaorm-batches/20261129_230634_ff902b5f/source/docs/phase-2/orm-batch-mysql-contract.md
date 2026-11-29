# 原生 ORM 批量与分块事务验收

事实源：WP05、rbatis/SeaORM 原事务适配契约及批量自增实际键发现契约。本项验证原生 API 到正式 AT 事务的完整路径，不将单一接口验收扩大为整个 ORM 生态。

1. rbatis 使用真实 CRUD `insert_batch`，覆盖 batch_size=0 的单语句、多行生成键、混合显式键、首行缺省而后行出现的可选列，以及六行按两行分块。SeaORM 使用真实 `Entity::insert_many(...).exec`、`exec_without_returning` 和同一借用连接上的重复分块调用。禁止改写为手写业务 INSERT 冒充原生 API。
2. 每条 SQL 的原回执保留。rbatis 原生分块聚合的 last_insert_id 是最后一块的回执 ID；SeaORM MySQL exec 返回其原 InsertResult，exec_without_returning 只返回影响行数。联试分别记录单条回执和 API 返回，不推算 ID，也不把最后一块首 ID 当作整个批次首 ID。步长 7/偏移 3 下六行分三块的原 ID 为 101/115/129，最后一行为 136。
3. 观察包装仅转发原 Executor/ConnectionTrait 并保存原 SQL/绑定数量/返回结果，不启用用户拦截器、不另开连接池、不授予 COMMIT。完整实际字段保留 DECIMAL 大整数及 scale 4、二进制、NULL、中文及含大整数 JSON；原生模型读取可见自身未提交值，独立连接保持种子值。
4. 一次全局事务登记同一分支，单语句一个 Undo，分块三个有序 Undo；全部真实键组成原锁集合，业务/原 Java Undo/SHA 同事务提交。原 Java parser 重读多日志结构，独立检查每一条日志的键与字段，TC 提交保留业务、补偿恢复种子，终态与原报文全部核验。
5. 后续块用真实重复主键触发 MySQL 1062。证明前面块实际执行而仍未提交；正式本地事务毒化，不能继续业务，显式回滚后种子恢复，零持久 Undo/分支/全局事务。原 API 错误不被转换为成功或重放业务。
6. 双 Rust 1.99/1.85、双决策重跑旧三项实体 CRUD 和新增四项批量，每种 ORM 各 28 笔、合计 56 笔原 TC 事务。独立 MySQL 夹具验证原回执与分块失败；隔离副本改变适配层原 ID 映射后，相同真实夹具必须失败。正常构建及默认有变化 COMMIT 门禁保持。

完整插件、通用分页/类型/关联/迁移、所有批量 API 与生产部署和 Phase 5–7 继续开放。若原生 API 对缺省字段有其既有语义，按实际生成 SQL 验证，不将其更改为另一套业务默认值策略。

原生 Decimal 的零值显示遵循 BigDecimal：种子 `0.0000` 的模型文本为 `0`，单独保存为 `native_expected`；不宣称该显示保留零值 scale。非零大整数/小数的原生文本逐字核验，全部数据库字段和 Java Undo（含零值）的 scale 4 另由独立 SQL/Java parser 核验。
