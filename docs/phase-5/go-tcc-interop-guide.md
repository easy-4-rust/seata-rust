# 原 Go TCC 与真实 Fence 事务

[契约](go-tcc-interop-contract.md)补齐独立 Rust TC 对原 Go TCC 的正常提交与回滚验收。原TCC代理负责登记、构造参数上下文、延迟报告及二阶段派发；业务对象通过原 `fence.WithFence` 将Fence操作和业务动作放在同一本地MySQL事务。

| GNU TC | 全局动作 | Try后金额 | 最终金额 | Fence状态 | 原分支 |
|---|---|---|---|---|---|
| Rust1.99 | commit | 93 | 93 | 1→2 | 3 |
| Rust1.99 | rollback | 193 | 200 | 1→3 | 5 |
| Rust1.85 | commit | 93 | 93 | 1→2 | 3 |
| Rust1.85 | rollback | 193 | 200 | 1→3 | 5 |

每版两个不同XID、两个分支；全局修订3→7，终态9/11，最终14条元数据回执及零分支/锁/claim/Undo。每原分支保留Try与Confirm或Cancel两条业务动作，Fence终态保留。两组为独立TC/数据库，编号相同不代表共用事务。

## 上下文与物理事务

原`tccParam`标签将id、amount、direction和中文marker带入登记上下文。Try提交后添加中文receipt，原延迟BranchReport以TCC类型1、Registered状态1、空resourceId发送更新applicationData。TC依据原分支身份处理报告，持久分支和原Confirm/Cancel回调逐字节保留更新JSON；原RM重新解码后业务对象再次验证receipt及原参数。

六阶段RR原始快照与派生表逐字节核对：Try阶段业务已扣款、Fence为1且只有Try动作；提交后Fence为2和Confirm动作，取消后Fence为3、Cancel动作并恢复金额。Fence表来自固定Java2.5原DDL，动作表属于自有业务夹具。

每版四个已提交本地事务分别对应两次Try、一次Confirm和一次Cancel。SQL日志核对原Fence INSERT或锁定SELECT/条件UPDATE位于动作INSERT之前，并与业务UPDATE在同连接、同BEGIN/COMMIT内；总共仅三次业务UPDATE、两次Fence INSERT、两次Fence UPDATE，无Fence删除、XA或Undo操作。

## 核验证据

- [总审计](evidence/go-tcc-interop-20261211_140503_0648e830/audit.json)，[Rust1.99](evidence/go-tcc-interop-20261211_140503_0648e830/)与[Rust1.85](evidence/go-tcc-interop-20261211_140503_1fb4fe84/)现场。每组12笔非登记原请求/响应对，含两个实际原分支回调；原SDK PID见各组`actor/process.json`。
- 每版19项离线复制证据反例全部拒绝，共38项：上下文receipt丢失、回调误用初始登记JSON、资源/类型/分支错误、提前Fence终态、动作缺失/错金额、Fence与业务拆事务、缺少锁定读取、业务重放、Cancel遗漏及错误终态。
- [清理回归](evidence/go-tcc-cleanup-20261211_140533_89029563/result.json)模拟源码漂移执行真实finally AST，仍清理SDK/桥接器并保留原异常；模拟钩子不算实时宕机测试。两SDK、两TC及桥接器正常退出，六个拥有者容器已清理。
- 每版340个执行输入、GNU TC原602个输入及制品摘要复核。固定Go原845文件仅0007/0008两处运输候选修改，TCC/Fence源码、其余843文件、模块依赖及Rust生产源码保持原字节，不应用AT专用0009。

运输候选历史RED/GREEN及25个PASS条目复用并独立复核，本次未重跑旧运输测试或完整Rust工作区。显式mTLS桥接不代表原Go SDK原生TLS。

该场景只验证正常TCC及原Fence同事务集成，没有宣称`WithFence`自动避免所有重复业务回调；幂等、空回滚、悬挂和宕机组合、Java TCC/XA、更多SQL/资源及完整Phase5–7仍开放，全计划未完成。

初步两组 `135926_49dd0127` / `135950_f92eb3eb` 也已完成，但仍含复用夹具的XA诊断文字；修正诊断后重新执行上述最终两组，只用最终输入支持当前源码结论。初步现场保留，不冒充当前执行来源。
