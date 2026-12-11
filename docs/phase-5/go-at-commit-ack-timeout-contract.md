# COMMIT 确认丢失后 SDK 宕机与 TC 超时接管

延续 Phase 5 Recovery Engine、Timeout Manager 与 Go 客户端兼容验收。基线 `72c1f6691c01c902c081013fd022e98e0048e6e0`，规格事实源仍为架构计划及本阶段契约，不初始化其他体系。

1. 双 GNU Rust 1.99/1.85，固定 Go 来源与 0007/0008 父候选；对比是否应用 0009。保持 TC、MySQL、透明 mTLS 桥接器连续运行。
2. 原 Go TM Begin 使用 20 秒超时，原 AT UPDATE 与原 Undo INSERT 同一本地事务。透明 MySQL 代理转发实际 COMMIT 并捕获真实 OK，独立 RR 一致性快照确认业务=193/Undo=1 后才丢弃 OK。保留原本地提交错误及类型。
3. 在原 TM 回调返回之前实际强退原 SDK，禁止释放 decision 标记，禁止发送 GlobalRollback/GlobalCommit 或重放业务 SQL。保存 SDK PID、退出码、TC 容器 PID/StartedAt 及原状态，确保不是 TC 重启恢复。
4. 新 SDK 使用全新进程与目录，仅从配置重新登记原稳定身份/资源；观察文件只提供原 XID 给只读 GlobalStatus，不可注入 RM 状态或替代 Undo。新 RM 不 Begin、不注册新分支、不重放 UPDATE。
5. 由 TC 真实墙钟超时及持久任务调度原分支回调，不人工修改 begin_time、timeout、任务或状态。记录原 Begin 超时、数据库墙钟、持久任务与状态变化；TC 最终原状态 13（TimeoutRollbacked）。
6. 父候选如错误上报 PhaseOneFailed，保存状态 13 但业务193/Undo1的不安全结果；0009 必须从原 Undo 补偿到200并同事务删除，订单1=100，原分支/锁/claim清零。只允许一次业务UPDATE与一次本地COMMIT尝试。
7. 核对原 MySQL COMMIT/OK、原 Undo 绑定及物理连接、不同 SDK PID/Seata 连接、无 TM 决议请求、实际超时与持久调度、原回调身份、补偿 SQL 原子性、全部源码/补丁/制品/依赖和拥有者清理。离线反例须能拒绝主动回滚、提前超时、同 PID、重启 TC、SQL重放及不安全基线冒充候选。

保持原 Go/Java Undo 格式、Rust生产源码及数据库结构不变。该场景不是数据库重启、TC同步宕机、所有SDK/SQL/模式或Phase6–7完成证明。旧 0009 RED/GREEN 复用并独立重核，不把新恢复联试计为新生产修复。
