# COMMIT 确认丢失后的超时接管

依据[契约](go-at-commit-ack-timeout-contract.md)，双 GNU Rust 1.99/1.85 对照验证了：MySQL 实际提交业务和原 Undo，但 SDK 收不到 OK；SDK 在 TM 回调返回前死亡，由新的 RM 接管，TC 原 20 秒超时任务决定回滚。

```mermaid
sequenceDiagram
    participant Old as 原 Go TM/RM
    participant DB as MySQL
    participant TC as 连续运行的 Rust TC
    participant New as 新 Go RM
    Old->>TC: Begin（20秒）与原分支登记
    Old->>DB: UPDATE、Undo INSERT、COMMIT
    DB--xOld: 实际 OK 被代理扣留后丢弃
    Note over Old: 原 Commit 错误返回后被强退，未发全局决议
    New->>TC: 同身份/资源重新登记
    Note over TC: 原 Begin 到期，持久调度任务运行
    TC->>New: 原 XID/分支 Rollback 回调
    New->>DB: 锁定原 Undo、补偿、删除 Undo、COMMIT
    New-->>TC: 原分支回滚成功
    TC->>TC: TimeoutRollbacked，关闭任务
```

图中补偿路径对应 0009 候选。父候选 0007+0008 会在未知本地提交后错误报告 PhaseOneFailed，TC 因此跳过资源回调；即使最终也是状态 13，业务仍不安全。

| GNU TC | SDK 候选 | 原/新 SDK PID | 超时后金额 / Undo | 结论 |
|---|---|---|---|---|
| 1.99 | 0007+0008+0009 | 58592 / 69620 | 200 / 0 | 接管完成 |
| 1.85 | 0007+0008+0009 | 57696 / 56988 | 200 / 0 | 接管完成 |
| 1.99 | 0007+0008 | 20280 / 64048 | 193 / 1 | 不安全基线复现 |
| 1.85 | 0007+0008 | 31476 / 19000 | 193 / 1 | 不安全基线复现 |

原/新 PID 以各组 `sdk-processes.json` 为准。四组在原 SDK 死亡及新 RM 登记后均保持原 Begin；原 SDK 死亡后的数据库墙钟早于原 begin_time+20000，完成后的墙钟已越过该期限。没有人工更新全局时间、状态或任务，也没有 GlobalCommit/GlobalRollback 请求。每组最终任务 kind=1/state=2/attempts=1、最后版本6，与原全局状态13一致。

## 证据与核验

- [总审计](evidence/go-at-commit-ack-timeout-20261211_133801_521380f9/audit.json)：候选 [1.99](evidence/go-at-commit-ack-timeout-20261211_133801_521380f9/) / [1.85](evidence/go-at-commit-ack-timeout-20261211_133823_79f299ed/)，父候选 [1.99](evidence/go-at-commit-ack-timeout-20261211_133834_073a0f34/) / [1.85](evidence/go-at-commit-ack-timeout-20261211_133844_6cf8cf9b/)。基线不计为安全功能通过。
- 每组六阶段原始 RR 一致性快照与派生表逐字核对。实际 COMMIT/OK、预编译原 Undo 五个绑定值、MySQL 物理连接及 SQL 日志证明业务与原 Undo 已同事务提交，候选原 Undo 读取/反向 UPDATE/删除又同事务提交，没有业务重放。
- 各组两代 SDK 是同一编译产物、不同 PID/目录和不同 Seata 通道。原登记成功响应文件分别绑定 PID/通道；新进程只登记并查询原 XID，不 Begin、不新建分支，观察文件不用于恢复 RM 状态。
- 四次原 SDK 实际强退，四个新 SDK 正常退出；TC/MySQL/桥接器均无重启，TC 容器身份、运行 PID、StartedAt 与原日志核对，12 个拥有者容器已清理。
- 候选各22项、基线各19项离线复制证据反例全部拒绝，共82项；包括提前超时、未关闭任务、TM主动回滚、TC重启、同PID、交换/复用通道、登记PID错误及原COMMIT/Undo/SQL检查。
- [新 runner 清理回归](evidence/go-at-commit-timeout-cleanup-20261211_134247_f8fdb851/result.json)：实际 finally AST 在模拟源码漂移和代理停止异常时继续停止 SDK/代理/桥接器，并保留原源码错误。此项使用模拟停止钩子，不计为实时容器故障注入。

本次仅新增夹具和独立核验，Rust生产、Go补丁及原Undo格式不变。每组仍核对原845文件、模块依赖及累计2/4个原文件差异，执行输入分别340/346个，GNU制品复用原602输入来源。0009原行为RED/GREEN和十个回归PASS条目复用并独立复核，不冒充新测试执行；本次没有重跑完整Rust工作区。

准备阶段首次因固定Go包缺失而失败，未创建容器，现场 `133646_69053094` 保留。Go包和GNU构建路径随后从已验证副本恢复，固定Java源码包重新下载并核对原SHA-256；没有改固定版本。独立审查指出的登记映射、解析字段及变量覆盖问题已修正，四组核验和全部反例重新执行通过。

本项完成提交确认丢失后的冷进程超时接管验证，数据库重启、TC同时宕机、更多SQL/模式、完整SDK与Phase6–7仍开放，全计划未完成。
