# 原 Go XA 与独立 Rust TC 联试

[验收契约](go-xa-interop-contract.md)覆盖双 GNU Rust1.99/1.85 下，原 Go TM、XA MySQL 驱动、XAResourceManager 和原回调处理器的正常两阶段提交与回滚。本次没有新增生产实现或更改 XA 源码。

| TC | 场景 | 原分支 | 阶段一外部金额 | 二阶段金额 | TC终态 |
|---|---|---|---|---|---|
| Rust1.99 | commit | 3 | 100 | 93 | 9 |
| Rust1.99 | rollback | 5 | 200 | 200 | 11 |
| Rust1.85 | commit | 3 | 100 | 93 | 9 |
| Rust1.85 | rollback | 5 | 200 | 200 | 11 |

各版本为不同 TC/数据库现场，每组两个独立 XID。分支编号相同不代表跨 TC 共用事务。每组两个全局修订均为3→7、最终14条元数据回执，分支/锁/claim/Undo为空。

## 实际两阶段证据

原 Go `tx.Commit()` 执行 XA END/PREPARE，并报告 PhaseOneDone；TM 在观察屏障处仍保持 Begin。独立 `XA RECOVER CONVERT XID` 每次只返回原 `xid-branch_id`，格式1、gtrid长度等于原字节长度、bqual长度0。此时普通一致性读仍看到业务原金额，证明业务未提前提交。

释放原TM后，实际原生分支回调带 XA 类型3、原资源/XID/分支；RM回执为提交完成5或回滚完成8。MySQL日志逐项核对同连接 XA START→UPDATE→XA END→XA PREPARE，然后另一物理连接执行原 XA COMMIT 或 XA ROLLBACK。每条业务UPDATE一次，没有普通COMMIT或Undo操作代替XA；最终XA RECOVER为空。

固定Go源码 `Tx.report` 的 resourceId/applicationData 为原空串；登记和二阶段回调携带真实资源。核验器按原语义分别检查，不补造报告字段。原BranchStatus枚举的 PhaseTwoCommitted=5；最初核验器误设资源字段和状态4的预期已纠正后再执行通过，未修改SDK或线上字节。

## 独立审计与范围

- [总审计](evidence/go-xa-interop-20261211_134854_b4ad1227/audit.json)，[1.99现场](evidence/go-xa-interop-20261211_134854_b4ad1227/)与[1.85现场](evidence/go-xa-interop-20261211_134913_a69744d2/)保存六阶段原始RR一致性快照、原Seata帧/实际交付副本、物理XA恢复和SQL日志。
- 每版12笔非登记原生请求/响应对，其中两个原分支回调；共享单通道完成TM/RM登记。两个SDK进程及TC/桥接器均正常退出，共六个拥有者容器清理且核对不存在，没有重启或强退。
- 每版16项离线复制证据反例均拒绝，共32项，覆盖XA改AT、错误身份/上下文、prepared错标识/多记录、提前可见、遗漏PREPARE、普通COMMIT冒充、错误决议、物理连接拆分、业务重放和错误回调/终态。
- [清理回归](evidence/go-xa-cleanup-20261211_135236_9281366a/result.json)执行真实finally AST，源码漂移异常仍先清理SDK/桥接器并保留原异常；停止钩子是模拟实现，不当作实时宕机验收。
- 两版各339个执行输入逐字节核对；GNU TC复用原602个输入的制品，原Go845文件仅0007/0008两处运输候选差异、其余843文件及模块依赖保持原字节。没有应用AT专用0009，也没有改变原Undo格式。

运输候选的旧RED/GREEN及25个PASS条目复用并独立复核，本次未重跑这些旧测试或完整Rust工作区。复核时旧D盘源码目录缺失，按历史845项摘要从本次相同候选来源恢复，再补原两个自有测试；恢复记录单独归档，不算新测试执行。

本项补齐正常Go XA互操作。Go XA宕机恢复、TCC、Java XA、更多SQL/资源及完整Phase5–7仍开放，全计划未完成。显式桥接提供mTLS，不能据此宣称Go SDK原生TLS已验收。
