# 原 Java 2.5 TCC 延迟报告与 Fence 互操作

[原 Java TCC 契约](java250-tcc-interop-contract.md)与[缺省报告兼容契约](tc-legacy-report-contract.md)已在 GNU Rust 1.99、1.85 及真实 MySQL 完成正常提交／回滚验证。

原 Java `AbstractResourceManager.branchReport` 未设置传入的分支类型和资源，发送默认 AT、空资源；已登记的分支仍是 TCC。修复前两版实际联试均在 Try 和 Fence 提交后收到明确拒绝，新增 receipt 未写入 TC。失败现场保留：[1.99](evidence/java250-tcc-interop-20261211_143048_f4bc2a89/)、[1.85](evidence/java250-tcc-interop-20261211_143148_237b4704/)，[官方源码与原帧独立审计](evidence/java250-legacy-report-source-20261211_144156_24c43278/audit.json)。

TC 仅对默认 AT 且资源缺省、原持久类型为 TCC／XA 的报告兼容。授权继续使用原持久分支的类型、资源、拥有者和当前连接登记目录，不修改原身份，不增加 AT 授权，不改 Java SDK 或消息字节。显式资源下的类型错配及其他错配仍拒绝。

| GNU TC | 原 TM 决议 | Try 金额 | 终态金额 | Fence 状态 | TC 状态／修订 |
|---|---|---|---|---|---|
| 1.99 | commit | 93 | 93 | 1 → 2 | 9／7 |
| 1.99 | rollback | 193 | 200 | 1 → 3 | 11／7 |
| 1.85 | commit | 93 | 93 | 1 → 2 | 9／7 |
| 1.85 | rollback | 193 | 200 | 1 → 3 | 11／7 |

各版为独立 TC、数据库和两个原 XID，不按相同数字跨组拼接事务。原 ProxyUtil 增强对象、注解驱动 Try 与原 TCCResourceManager 回调，原 SpringFenceHandler 将 Fence、动作记录和业务 SQL 放在同一个本地事务。四次事务从实际 `SET autocommit=0` 到 COMMIT 逐物理连接核对，包含 Confirm／Cancel 的锁定 Fence 读取与更新；无观察器补偿或手工分支调用。原业务三条 UPDATE 各一次。

原延迟报告新增中文 receipt，登记上下文不含 receipt，报告、持久 applicationData 和 Confirm／Cancel 上下文保留原字节。每版 12 对事务请求／响应、10 组原合并请求；逐 XID 核对提交／回滚决议，报告类型为默认 AT，登记及回调为 TCC。四阶段 RR 快照独立核对最终 93／200、各 14 条 TC 回执，分支／行锁／claim／Undo 清零。

- [双版 Java TCC 总审计](evidence/java250-tcc-interop-20261211_145616_a3c5b4fa/audit.json)：[1.99 现场](evidence/java250-tcc-interop-20261211_145616_a3c5b4fa/)、[1.85 现场](evidence/java250-tcc-interop-20261211_145616_571fdef5/)。各 329 个执行输入、223 个实际依赖、310 个原客户端源码对应关系、75 个原文模块／资源及实际类加载位置核对。Spring 5.3.39、ByteBuddy 1.14.15 遵循固定原源码 POM，未改变原 SDK 版本。发行来源核验不等同 PGP 签名验证。
- 每版 21 项离线复制证据反例全拒，共 42 项，含默认 AT 报告被改为 TCC、交换两个原 XID 的合并 TM 决议、丢失 receipt、错误 Fence、物理事务拆分和业务重放。反例不操作真实数据库。
- [完整修复回归审计](evidence/gnu-tc-legacy-report-20261211_144700_3ce78bbc/legacy-report-audit.json)：双版先实际行为 RED，再 GREEN，每版 6 次正常／兼容接受、16 次类型／资源／拥有者／当前登记目录拒绝，拒绝保持修订及上下文。工作区每版默认 971 PASS／294 ignored，TLS 981 PASS／297 ignored，目标严格 Clippy 和格式检查通过。ignored 不计为执行通过。
- 当前 GNU 制品来自新 604 输入，不复用修复前 602 输入证明。32 组真实数据库服务用例、44 个默认测试程序、4 次 PID1 SIGTERM／SIGINT 正常退出及制品字节核对通过。GNU 拥有者 81 个容器已清理；完整工作区在 Windows 实际执行，GNU 工作区范围仅 TC。
- [清理回归](evidence/java250-tcc-cleanup-20261211_150049_2dd2255f/result.json)执行真实 runner finally AST，以模拟进程钩子核对原异常保留和停止调用；[实际清理复查](evidence/java250-tcc-interop-20261211_145616_a3c5b4fa/final-cleanup.json)核对本增量容器标签均无残留。两组实际 Java TC／MySQL／迁移共六容器已清理。

准备期间的 TLS 下载中断保存在依赖记录；首次资源夹具误把多个不透明资源合为一个字符串，两次失败不计行为 RED；首次 GNU 矩阵把新用例放在 crash 现场后重置数据库的失败保留，修正排序后完整重跑。核验器按实际 Java SQL 的事务起始及空白格式修正后，双版证据和全部反例重核通过。独立只读审查未发现阻断问题，未冒充审查者自行运行测试。

本次生产修改仅 TC 默认报告兼容，未修改 Undo 格式、持久结构、公开 API。桥接器只运输原消息，显式 mTLS 桥接不等同 Java SDK 原生 TLS。正常原 Fence 路径通过不证明重复回调、空回滚、悬挂、宕机恢复和证书生命周期全部完成；其他模式故障及完整 Phase5–7 继续。
