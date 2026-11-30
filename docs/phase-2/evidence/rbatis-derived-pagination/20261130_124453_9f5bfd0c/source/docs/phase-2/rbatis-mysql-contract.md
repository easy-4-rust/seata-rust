# rbatis 独立 MySQL AT 适配契约

## 原生分页增量：实施与验收要求

单层派生统计增量：对原已允许的 `COUNT(*) FROM (单表 SELECT) AS alias`，显式模板计划可将内层 MySQL 逗号分页等价规范化，并正确重排末两个占位符。COUNT(1) 的同形模板沿用已有等价规则；必须保留内层 LIMIT/OFFSET，统计的是用户给出的派生结果集。嵌套层级、外层过滤、跨表、函数和普通 COUNT API 的原边界不扩大。原 token 中字符串/引用标识符里的 LIMIT、逗号和括号不能参与分页识别；先完成完整词法保真及原只读守卫，再执行参数校验和查询。

HTML/手写模板增量：支持原生 HTML `Page<T>` 自动分页、`htmlsql_select_page!` 及带 do_count 分支的 `pysql_select_page!`。模板内建 COUNT(1) 和 MySQL LIMIT offset,count 只能经完整词法/AST 核验后等价规范化；COUNT(column)、UDF、控制语句和原不支持形状继续拒绝。逗号分页中的占位符必须保持 MySQL 的原绑定语义，统计去掉分页时先校验原分页参数预算。统计/分页只修改 AST 的对应节点，不通过搜索字符串截断 SQL；字符串中的 order by/limit/问号不得改变谓词或参数。原通用 SELECT/COUNT 识别器的准入边界保持，新增密封模板计划负责这种显式规范化。两版真实数据库、原事务交还/取消/RR、原 TC 提交/补偿及参数置换反例必须通过后，才能声称所测模板接入完成。

原生 `pysql_select_page!` 不得通过放开任意拦截器接入。新增一次性、独占拥有原执行器的分页执行器：只安装自己拥有的原 PageIntercept，保持无池、无默认日志；同步消费本次宏的 count/select 标记，再校验原 SQL 和参数，重写后再次通过正式 SELECT/COUNT 准入。分页只读，同一原 RR 事务内统计与读取；不提交、不新增分支、不改 Java Undo/SHA。每个包装器只允许一次 count→select 或无 count 的 select 序列；取消、错误、重叠或重复调用后拒绝继续使用该包装器。消费包装器后交还同一个原执行器，继续原事务准备或回滚；丢弃包装器沿用原事务回滚/关闭语义。

验收必须覆盖原生宏第二页、总数、无 count、零匹配、分页预算、配置注入拒绝、重复/重叠状态、取消和同事务 RR；两版真实 MySQL 与原 TC 事务联试后才可标记该增量完成。旧执行器不自动安装任何插件。HTML 自动分页、全部自定义模板/插件及整个 rbatis 生态仍需按实际覆盖继续交付。

延续原架构计划的数据库核心独立与“更多 ORM”要求。保留已有 SeaORM；新增 rbatis 适配必须复用正式 MySQL AT 事务，不为 ORM 引入另一业务连接、独立 COMMIT 或不同的 Undo 格式。当前先完成依赖兼容基线，本文后续实施与现场验收要求仍开放，不能将无数据库探针计为正式适配器交付。

## 接入与事务约束

rbatis 的 `Executor: RBatisRef`、`RBatisRef: Any` 要求执行器拥有静态生命周期，因此适配执行器拥有原 `MySqlLocalTransaction`，用互斥量串行化访问；消费适配器后显式交还同一个事务，继续原 prepare/锁/提交授权/回滚/恢复流程。禁止复制原连接、发布原始连接或创建独立事务入口。丢弃未交还的执行器沿用原事务关闭语义。

```mermaid
flowchart LR
    CRUD[rbatis CRUD / 动态 SQL] --> EXEC[独占拥有原事务的 Executor]
    EXEC --> GATE[原 SQL 准入与精确绑定]
    GATE --> TX[同一 MySQL AT 事务]
    TX --> AT[原镜像 / Java Undo / SHA-256]
    EXEC --> RETURN[消费执行器并交还原事务]
    RETURN --> PREPARE[原准备 / TC 锁 / 提交授权]
```

原 `exec` 回执必须返回原语句的影响行数和完整 u64 插入 ID。读取复用原密封 SELECT/COUNT、RR 快照、元数据锁、预算、取消/超时和 poison 边界。浮点数不得冒充 DECIMAL，NULL 与 JSON null 独立，未知扩展值、深嵌套容器、控制语句和未认证 SQL 必须拒绝。事务核心不得依赖 rbatis。初始化使用无池、无默认参数日志的元数据引擎；首期拦截器准入要显式定义，不能静默忽略用户配置。

## 当前发布版兼容基线

核对发布包而非浮动 master：rbatis/rbdc 4.9.11、宏驱动/codegen 4.9.8、rbs 4.8.4。原始依赖解析在 Rust 1.85 下失败；兼容解析仍不能避开上游未声明的语法/库特性要求。降级的已检查候选也出现同类依赖问题，不能仅凭版本号认定兼容。

以具备原许可证和逐文件来源摘要的独立维护补丁验证当前发布版：

- scraper 0.27.0：将三个 let-chain 条件改写为保留原条件顺序和短路语义的嵌套条件。
- rbdc 4.9.11：通过 blanket 实现的对象安全 Any 桥保留原连接选项的共享/可变 downcast，避免 trait upcasting；不要求第三方驱动新增实现方法。
- rbatis 4.9.11：用同类 Any 桥保留原拦截器 lookup；原分页零大小分支不变，在其后用余数判断替换新版本标准库方法。
- 宏驱动 4.9.8：py_sql/html_sql 从传入 Executor 查询方言，替代直接进入其元数据引擎查询方言，避免为了方言构造虚假连接池。真实 CRUD/动态 SQL 测试先复现原报错再验证补丁。移除 Rust 1.85 不识别的新 lint 名称。

`third_party/*/SEATA_PROVENANCE.json` 绑定原发布包 SHA-256、每个上游文件与维护后文件；`SEATA.patch` 给出完整差异。补丁首先仅由独立 `tools/rbatis-compatibility` 的 patch/lock 使用，不修改正式工作区的依赖图。正式适配器接入及发布时必须显式集成这些补丁；下游不会自动继承本仓库根 patch。

## 验收与未完成范围

兼容探针必须在 Rust 1.85/1.99、同一 lock 与源码下实际编译运行：原生 CRUD 四操作、自定义执行器不建池、py_sql/html_sql/sql 的分派与原序绑定、精确 DECIMAL/JSON/u64/NULL、downcast 身份/可变性/类型拒绝、拦截器类型及分页边界。捕获执行器只证明宏调用路径，不能证明数据库行为。

正式适配器仍须补齐：精确输入/输出及拒绝路径单测、真实 MySQL CRUD 和原 TC 提交/补偿、同事务 Undo/SHA 原子持久化、原 Java parser 重读、锁/回调、原事务交还、取消/丢弃后的连接关闭与恢复。两版全工作区和受影响包检查通过后才能声称首期 adapter 完成。全部 rbatis 分页/插件/迁移/关联和其他模式按原生态范围继续交付。

依赖审计使用现有 RustSec 快照且保留全部发现。兼容补丁不构成生产安全准入；尤其需核对 rbatis 依赖是否使原先不在正常图中的 time 告警变为实际依赖。WP05/WP07 和 Phase 5–7 总门禁不因此关闭。

## 正式执行器首期实施

新增独立 `seata-orm-rbatis` 工作区 crate，事务核心不依赖 ORM。提供真实 Executor/RBatisRef、公开有界 DML Statement 适配，以及原 SELECT/COUNT 的查询分派。参数支持精确整数/二进制/文本/NULL、rbdc Decimal/Json/Date/Time/DateTime/Timestamp 的已认证表示；Timestamp 的整数单位按原 rbdc 毫秒解释，不伪作秒。结果的 JSON 与日历值返回无损文本，TIMESTAMP 文本来自已认证 UTC 会话并显式标注 +00:00；原生 rbdc 毫秒 Timestamp 不能承载的微秒不得截断。通用 JSON 原生类型的二次编码等上游差异仍须按完整生态要求继续处理，不冒充所有 ORM 类型兼容。

初期不运行用户拦截器：若元数据引擎已经配置池或拦截器，该次执行明确拒绝，不静默套用可能绕过准入的重写。后续插件准入继续开放。SQL 拒绝、配置拒绝和未轮询 future 的参数拒绝都必须安全释放任意深度的拥有式 RBS 容器；先在同步入口完整校验，再构造异步执行 future。取消后的事务毒化/连接关闭沿用核心。

rbdc 维护副本将 lru 精确升级到官方 0.18.2，保留原 StatementCache API，以处理 RUSTSEC-2026-0002/2026-0253。必须执行真实缓存替换、可变读取与淘汰测试和版本/来源审计，不能通过忽略告警通过。正式执行器以原 TC 下三类原生 CRUD 的双版本提交/补偿作为首期现场，逐字段验证模型读取与原 Undo/SHA/锁/回调；控制语句、配置与预算拒绝、RR、取消和丢弃不得省略。

原生 DateTime 依据 rbdc MySQL 编码器按日历字段写入，不按序列化文本中的 offset 平移；同时保留精确纳秒检查，亚微秒不得截断。依赖 uuid 精确约束 1.26.1，避免正式接入激活旧 lock 中不支持 1.85 的可选版本。
