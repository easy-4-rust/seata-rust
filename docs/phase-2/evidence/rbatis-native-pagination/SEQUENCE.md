# 原生分页并发、源码反例与 GNU 现场

对应 [rbatis 契约](../../rbatis-mysql-contract.md)中一次性分页视图的重叠、错误与取消要求。最终证据为 `sequence_20261130_110247_b525a391`，复核入口为 `tools/formal-source-junit/validate_rbatis_page_sequence.py`。生产 Rust、Cargo.lock 及维护驱动未修改。

## 真实屏障

测试通过独立管理连接锁住业务表，同时持续驱动第一个原生分页查询。第三条连接从原 MySQL PROCESSLIST 确认该查询正在等待表元数据锁，之后才在同一视图发起第二次调用。第二次调用必须在数据库解锁前被拒绝；解锁后第一个查询必须因序列已经失效而拒绝，后续调用仍拒绝。消费视图后，同一个原执行器仍能读到两行，并正常回滚；独立 SQL 再次确认物理行数为二。

```mermaid
stateDiagram-v2
    [*] --> Ready
    Ready --> Counting: count 标记
    Ready --> Selecting: 无 count 的 select
    Counting --> AwaitSelect: 状态仍为 Counting 才能确认完成
    AwaitSelect --> Selecting: select 标记
    Selecting --> Done: 状态仍为 Selecting 才能确认完成
    Counting --> Rejected: 重叠、错误或取消
    Selecting --> Rejected: 重叠、错误或取消
    AwaitSelect --> Rejected: 非法调用
    Done --> Rejected: 复用
    Rejected --> Rejected: 后续调用均拒绝
```

这次特意测试了“已被拒绝的查询后来完成”的路径，而不是只检查第二个 future 返回错误。另一个真实测试覆盖伪造请求、双标记、深度 40000 的未轮询拥有式参数；标记被清空，原三个事务正常回滚。既有组件入口同时重新执行分页总数、第二页、RR、无统计、零匹配、预算、插件、写入、重复、未轮询及实际取消测试。

## 执行矩阵

| 执行环境 | Rust 1.99 | Rust 1.85 |
| --- | --- | --- |
| Windows 原工作区 | 3 项真实数据库测试通过 | 3 项真实数据库测试通过 |
| Windows 隔离 crate 基线 | 3 项真实数据库测试通过 | 3 项真实数据库测试通过 |
| 隔离故障源码 | 4 个实际编译的程序在目标断言失败 | 4 个实际编译的程序在目标断言失败 |
| GNU/Linux | 3 项真实数据库测试通过 | 3 项真实数据库测试通过 |

共 18 次通过的数据库测试执行，其中隔离基线是重复验证，不是额外产品能力。GNU 使用已有固定 Ubuntu 镜像和实际 ELF，在本次自有 MySQL 的网络命名空间通过 127.0.0.1:3306 连接；独立验证器核对二进制摘要、实际编译器标记、挂载、只读根、网络模式、原进程输出和容器退出码。四个 GNU 容器与 MySQL 容器均在 owner/image 身份核对后删除，数据库目录保留。

## 有效反例

隔离副本分别移除序列复用比较、将完成时的状态比较改为无条件写入、跳过请求预算、允许额外拦截器。八个程序均编译成功后实际运行，在原测试断言失败；尤其无条件完成会真的恢复已拒绝序列，并触发 `completed count revived a rejected pagination sequence`。编译失败不算有效反例。

独立验收另执行八项证据削弱：删除真实等待证明、伪造首个查询拒绝、伪造原事务健康、弱化深度、改写二进制摘要、删掉故障拒绝、伪造 GNU 编译器、脱离原 MySQL 网络。每次重算整个 catalog 后仍被拒绝，前后原基线通过。审计记录见最终 packet 的 `audit/validation.json`、`audit/evidence-controls.json`。

第一次运行 `sequence_20261130_110009_4c3eee09` 在 Windows 链接器 LNK1104 文件占用处停止。它已有的真实结果和原始失败保留，但没有计入最终八项故障矩阵。最终控制器将反例构建放到独立目标目录后完整重跑。

## 回归与边界

受影响 crate 的两版 all-features 测试各 8 passed、0 failed、5 ignored，Windows all-targets/all-features 严格 Clippy 与 GNU default all-targets 严格 Clippy 通过。五项 ignored 不计为默认运行通过，表中的指定数据库入口另行实际执行。本次未重复全工作区测试；沿用生产代码未变时前次工作区证据。

前次 12 笔原 TC 提交/补偿证据经原独立 verifier 再次通过，来源文件保持一致；本次新增原 TC 事务数为零，不把本地 GNU 数据库测试称作 GNU Java TC 全链路。前次搬迁 SDK 四配置证据继续有效。

由此补齐当前选定 `pysql_select_page!` 模板与一次性事务视图的并发、源码反例及 GNU 组件验收。完整 HTML 自动分页、自定义模板、用户插件和全部 rbatis 生态仍开放；默认有变化 COMMIT、完整 WP05–WP07、Phase 4、Phase 5–7 与生产安全门禁均未关闭。
