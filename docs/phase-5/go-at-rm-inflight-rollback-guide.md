# RM 在补偿 UPDATE 执行中丢失后的恢复

对应 [契约](go-at-rm-inflight-rollback-contract.md)，基线 `7841d65a6ee90d2eaaf8d10234ff96ebf42ec218`。本轮只终止 Windows Go 共享 TM/RM 进程；Linux TC 和 MySQL 保持运行，不重启 TC。Rust 生产、Cargo、数据库持久格式、原 Go Undo 和既有 0007/0008 候选均未修改。

## 最终证据

[双 GNU Rust 1.99/1.85 独立审计](evidence/go-at-rm-inflight-rollback-20261211_125925_2cface0c/audit.json)核对每版一个原回滚 XID、两个不同 SDK PID 和两条完成原 TM/RM 登记的连接。

1. 原 prepare 进程将订单 2 从 200 更新为 193，与原 Undo INSERT 在同一事务提交；订单 1 保持 100。
2. 一阶段结束后安装自有测试触发器，仅在订单 2 的原反向 UPDATE（193→200）内等待专用命名锁，取得后立即释放，保持 NEW.amount 的原值；锁获取失败则产生无效 NULL，不能作为成功放行。触发器没有独立提交，不把业务 SQL 改写成另一个实现。
3. 自有 MySQL 会话持有该命名锁。原 Rollback 请求直接送达 RM，无原帧扣留。`metadata_locks` 证明原 SDK 的 SQL 信息正是反向 UPDATE，向自有持有者等待 PENDING/EXCLUSIVE 命名锁；同一事务已经持有订单 2 和原 Undo 的授予行锁。
4. 终止旧 Windows SDK，释放自有 SQL 持有者，等待旧数据库线程消失。数据库可先完成旧语句，再因断连回滚未提交事务；一致性快照确认业务仍为 193、原 Undo/context 字节完整，TC 原分支/锁仍在。
5. 全新 recover 进程通过原 SDK/数据源登记，持续运行的 TC 在新连接重试同一分支。新进程从原 Undo FOR UPDATE 读取，执行反向 UPDATE、删除 Undo，在同一物理事务 COMMIT。

SQL 日志严格区分两次反向 UPDATE 尝试：旧线程有原 Undo 读取和 UPDATE 尝试，没有对应 COMMIT 或 Undo 删除；新线程仅一次成功提交，读取、反向写入、删除及 COMMIT 有序且同连接。最终订单 1=100、订单 2=200，Undo=0，没有 GlobalFinished 插入，TC 状态 11、分支/锁/claim 清零。

TC 的容器 ID、宿主 PID、StartedAt 在 SDK 丢失前后保持，原始日志只有一次 ready 和最终正常 stopped，没有 TC kill/restart 命令。每版旧 SDK 非零退出、新 SDK 正常退出；两个版本共两个 SDK 强退、两个新 SDK 正常退出、两个 blocker SQL 会话释放、六个自有容器清理，TC SIGKILL 次数为零。

活跃 TC 的每个检查点使用同一 MySQL 观察事务的 REPEATABLE READ 一致性快照，输出带组标签的原始行；全局/版本/分支/回执/锁/业务派生文件逐字节与原输出核对。不能把多次查询取得的不同版本拼接成一份持久快照。回执 operation_id 按现有 VARBINARY(128) 约束检查，覆盖网络短编号及后台恢复的字符串操作标识，digest 始终为 32 字节。

每版 339 个执行输入与最终文件一致；845 个原 SDK 文件只含既有两个候选差异，依赖文件及校验和保持，GNU ELF 复用的 602 个构建输入仍一致。既有 [25 项 SDK 目标回归/TDD](evidence/go-eof-reconnect-20261211_120529_21f41367/audit.json)复用而非本轮重新执行。旧 phase 文件仅供观察器取 XID，不作为 Undo 或旧内存来源；恢复进程没有 Begin、新分支或前向业务写入。

## 反例、审查和探索现场

每版十六项离线反例均被拒绝，覆盖原帧/摘要/Undo、缺失锁定读取、Undo 删除脱离事务、错误 blocker、以 SELECT 等待冒充 UPDATE、缺失 Undo 授予锁、错误事务关联、旧线程 COMMIT、重复成功补偿、相同 PID、恢复 Begin、进程/连接交换、丢失一致性快照边界和 TC 重启。这些是复制证据的检查，不是线上故障注入。

独立只读审查未发现可操作问题。[五份 runner 的实际 finally AST 回归](evidence/go-at-cleanup-regression-20261211_125924_1ef73976/result.json)通过，包括新 runner 在传播源码漂移异常前依序调用 SDK、blocker、桥接的清理钩子；该隔离检查模拟停止钩子，实际容器/SQL 会话清理由运行现场另行核对。

| 探索现场 | 结论 |
|---|---|
| [首个行锁探针](evidence/go-at-rm-inflight-rollback-20261211_124649_b3852b11/rollback-wait.json) | 实际卡在补偿前镜像 SELECT FOR UPDATE，未达到本组 UPDATE 内中断要求，保留而不计为最终通过。 |
| [触发器创建失败](evidence/go-at-rm-inflight-rollback-20261211_125046_7d4c502d/failure.json) | mysql CLI 把复合语句按分号拆开，错误 1064；自有容器已清理，改用单语句触发器。 |
| [命名锁探针](evidence/go-at-rm-inflight-rollback-20261211_125157_dbbb60b3/result.json) | 真正 UPDATE 等待及恢复已观察，最终源码一致性采用本页顶部双版本审计。 |

## 运行与范围

固定归档、Go/JDK、缓存镜像及原 GNU 构建现场须先存在；脚本不会安装或升级工具：

```powershell
python tools/formal-source-junit/go_at_cleanup_regression.py
python tools/formal-source-junit/go_at_rm_inflight_rollback.py 1.99 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_rm_inflight_rollback.py 1.85 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_rm_inflight_controls.py <1.99现场目录>
python tools/formal-source-junit/go_at_rm_inflight_controls.py <1.85现场目录>
python tools/formal-source-junit/go_at_rm_inflight_audit.py <EOF-TDD目录> <1.99现场目录> <1.85现场目录>
```

测试触发器仅提供 DML 内的可观察等待门，不代表普通生产触发器的完整 AT 兼容验收。Windows RM 强退不等于 Linux RM SIGKILL；原 TM 随进程一起被杀，没有返回值，不声称返回 UnknownOutcome。mTLS 仍由透明桥接提供。数据库同时宕机、COMMIT 确认丢失、多资源/端点、更多 SQL、混合 Undo、gRPC、完整 SDK 与 Phase 5–7 继续开放。Go SHA-256 仅独立观察；Rust 生产未改，本轮未重跑完整 Rust 工作区，完整计划未完成。
