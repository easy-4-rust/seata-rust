# rbatis 原生分页：首期事务链路与剩余验收

当前已由[HTML 与手写模板增量](../rbatis-html-pagination/README.md)使用密封 AST 计划替代旧字符串分页改写，并重新执行原 TC、并发/取消与 GNU 现场。下文及 SEQUENCE 文档保留各自历史实现范围；完整模板/插件和全计划门禁继续。

后续[分页并发、源码反例与 GNU 现场](SEQUENCE.md)已补齐选定一次性视图的真实锁等待、拒绝后不能恢复、伪造标记与深参数验证。两版 Windows 原工作区、隔离副本和 GNU 各六项数据库执行通过，八个实际编译的故障程序及八项重算摘要证据反例均被拒绝；前次原 TC 十二笔证据重新核验通过，本次没有新增 TC 事务。下文“尚未关闭”中的并发、源码反例和 GNU 组件项已由该增量更新；完整 HTML/自定义模板/插件及全计划仍开放。

对应原架构计划“更多 ORM”、[rbatis 契约](../../rbatis-mysql-contract.md)的原生分页增量。当前已实现一次性原事务分页视图，并取得下列现场证据；完整分页生态及全部计划没有完成。

## 行为

`RbatisMySqlPageExecutor` 消费原 `RbatisMySqlExecutor` 和有界原生 `PageRequest`；调用方将其 `page_request()` 交给原 `pysql_select_page!`。视图没有业务池、原始连接或提交入口，只拥有自己的 PageIntercept。count/select 标记在同步查询入口消费，一次性状态拒绝重复、重叠或错误后的复用；未轮询及取消 future 的守卫封闭当前分页视图。统计和取页都进入原 AT 事务、原 RR 快照；消费视图后交还同一个原执行器。

原 SQL/绑定先通过核心准入，插件仅使用有界浅层占位值删除尾部参数，原精确参数不交给插件。插件生成的固定 COUNT(1) 转为等价 COUNT(*)；只规范化插件自己追加的 MySQL `LIMIT offset,size` 为核心接受的 `LIMIT size OFFSET offset`。随后重新校验完整 SELECT/COUNT、精确参数数量与分页预算，再执行原事务。原输入、字符串字面量及用户已写 LIMIT 不做这种尾段替换。旧执行器保持不安装插件。

## 真实结果

| 证据 | 范围与结果 |
| --- | --- |
| `red_20261130_103418_e26912d9` | Rust 1.99/1.85 的原生宏在真实 MySQL 上均因 `PageIntercept not found` 失败。测试在断言前已回滚/关闭原事务，独立 SQL 各确认三行。 |
| `green_20261130_103902_71bca0ea` | 首次实现遇到核心逗号分页拒绝，原失败保留，没有计为通过。 |
| `green_20261130_104023_c0ef9a97` | 修正限定尾段规范化后，两版首轮组件现场通过。 |
| `green_20261130_104747_201b093a` | 最终两版实际数据库组件通过：第二页/总数、外部提交后原 RR 快照仍为三行、无统计、零匹配、四种非法预算、额外插件拒绝、写入拒绝、重复序列拒绝、未轮询 future、真实元数据锁等待取消及原事务毒化。最终独立 SQL 为四行。 |
| `20261130_104512_7c6632d9` | 首次 TC 控制器在创建 MySQL/TC 前被严格 Clippy 拒绝，保留完整来源和失败命令，没有事务通过声明。 |
| `20261130_104719_258bfb60` | 两版 × 提交/补偿 × 原生 INSERT/UPDATE/DELETE，共 12 笔原 Java TC 事务。分页读取同一未提交业务结果并交还原执行器；原 Undo/SHA、锁、原 Java parser、回执和同分支回调通过独立验证。 |
| `audit/validation.json` | 最终默认工作区两版各 928 passed、0 failed、277 ignored；两版适配 crate 严格 all-targets/all-features Clippy 通过。四项分页证据削弱重算整个 catalog 后仍被拒绝，修改前后基线通过。 |

`sdk_20261130_105131_bb7017ec` 从产品提交 `aac9ede0c` 两次导出相同 ZIP，搬迁后两版默认/Axum 四种配置实际构建运行并输出原生分页执行器 trait 标记。独立审查核验原 Git blobs、来源路径及全部 17 条成功命令；这是新类型消费检查，没有执行数据库事务。导出器十项测试通过，见 `audit/sdk-independent-review.json`。

这里的组件现场是 Windows 原生进程和自有 MySQL。277 个 ignored 没有计为默认工作区通过项；上表指定的数据库入口另外实际执行。未运行 GNU 分页现场。原 TC 控制器使用固定原 JAR、原 Java Undo parser、真实 SQL/协议帧，独立 verifier 也核验每笔分页总数、首个 ID、页参数及原执行器身份。自有容器在核验 owner/image 后删除，数据库目录保留，未清除失败现场。

## 尚未关闭

真实重叠分页调用专项、编译源码反例以及 GNU 运行验收继续；完整 HTML 自动分页、自定义 SQL 模板和用户插件准入仍开放。`pysql_select_page!` 的实参求值发生在上游宏内，调用方应使用本视图已经验证的 `page_request()`，不把任意未验证请求当作适配器保证。

这是预发布增量。默认有变化 COMMIT 门禁、Java Undo 格式、原 SHA 持久化、Rust 1.85 基线均保持；没有新增依赖。最新完整锁安全扫描的两个既有发现仍按上一增量的[依赖审查](../java-rust-http-axum/DEPENDENCY_REVIEW.md)保留，未宣称全锁安全准入。WP05–WP07、Phase 4 和 Phase 5–7 剩余工作继续。
