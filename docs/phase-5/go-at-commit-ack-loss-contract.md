# Phase 5：原 Go 业务 COMMIT 已提交但 OK 丢失

基线 `35398088783b76ece0685e5273cbec4e6c5ecbd9`，延续全局事务故障与原子 Undo 验收。使用固定 Go 来源及既有 0007/0008；TC、MySQL 和同一 SDK 进程持续运行，单独验证业务数据库的第一阶段确认丢失。

1. 双 GNU Rust 1.99/1.85。原 AT UPDATE 将订单 2 从 200 改为 193，并将原 Undo INSERT 放入同一个本地事务。原分支/锁登记成功，原 TM 仍持有同一 XID。
2. 只对自有回环 MySQL 连接做透明包观察：定位实际执行原 Undo INSERT 的物理连接，将其原 COM_QUERY COMMIT 交给数据库，完整捕获真实 OK，禁止将这个 OK 交给 SDK。不能在 COMMIT 之前断开来冒充已提交未知结果；不改 SQL/参数/原响应内容。
3. OK 扣留时用独立非代理观察连接核对业务=193、原 Undo/context 已持久、TC 原 Registered 分支/锁仍在，并保存原 MySQL COMMIT/OK、物理连接 ID 和 SQL 事务日志；之后关闭该连接使原 Commit 返回错误。
4. 完整保留原本地 Commit 错误/类型和 TM 后续错误，不把普通 Go 错误包装成 Rust UnknownOutcome。回调返回该错误让原 TM 发起原 XID 全局回滚；不可重放业务 UPDATE 或重新 Begin。
5. 先核验 0007+0008 基线是否把提交未知上报为 PhaseOneFailed，导致 TC 跳过补偿、释放分支/锁而业务和 Undo 留存。若实际出现，保存为不安全基线，不能把“全局状态 11”单独算成功。
6. 修复候选只能保留已注册、待协调的分支，不得在 COMMIT 已调用而结果未知时发送明确 PhaseOneFailed；提交前确认回滚的真实失败仍须上报，连接仍失效，原错误及事务身份保持。TC 的 PhaseOneFailed 兼容语义不改。
7. 候选需先有行为 RED/GREEN。若修改原测试中与新语义冲突的断言，必须明确列出并保留原逻辑，不能跳过或删除该回归。候选补丁父摘要、依赖关系、845 个原文件及 Go 模块摘要逐项核对，不能称未修改原上游 SDK 通过。
8. 同一实际 OK 丢失故障下，候选原 TM 回滚须触发原 RM 从已持久 Undo 执行一次补偿、同事务删除，最终订单 1=100/订单 2=200、Undo=0、TC 状态 11/分支/锁/claim 清零。业务 UPDATE 一次、COMMIT 不重试；原数据库/TC/SDK 均不重启。
9. 原始 MySQL/Seata 帧、捕获/实际交付事实、同一进程/容器、持久一致性快照、SQL 事务、候选 TDD/原回归、离线错误反例、制品/来源及自有清理均须独立核验后再完成本组。

MySQL 代理只监听自有回环并指向本组 Docker 端口，认证内容不记原字节。原 Go/Java Undo 格式及 Rust/Cargo/持久结构保持；本组不是数据库重启/同时丢失、TC 元数据 COMMIT 故障、原 Go 原生 TLS、更多 SQL/多资源、gRPC 或完整 SDK/Phase 5–7 验收。
