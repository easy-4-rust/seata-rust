# 原 Go TCC 与独立 Rust TC

基线 `0756173a623d9145c4318a9b869d93cbd7169d04`，延续 Phase5 客户端兼容。Brownfield 增量验收，仅新增夹具/证据，规格事实源为既有架构计划及本契约。

1. 双GNU Rust1.99/1.85，固定Go845文件仅既有0007/0008运输候选，TCC/Fence源码和依赖保持原字节。TC仅授权原稳定身份的 `go-tcc-order-action` TCC资源，不把DSN当TCC资源。
2. 原 `NewTCCServiceProxy`、原分支登记/延迟BranchReport及原TCCResourceManager执行Try/Confirm/Cancel。业务对象实现原TwoPhaseInterface，原SDK负责构建/解析BusinessActionContext，不由夹具发送原生协议代替。
3. 两个原全局commit/rollback，各不同XID/分支。Try在真实MySQL同一本地事务调用原 `fence.WithFence`、写动作记录并扣7；Confirm记录确认保持93，Cancel记录取消并补7回到200。原Fence表采用固定Java2.5原DDL，Try状态1、最终2/3。
4. 参数通过原tccParam标签进入ActionContext，包含订单、金额、方向和中文标记；Try成功后补充中文receipt，原延迟报告必须携带该更新。TC持久分支与二阶段回调须逐字保留原更新applicationData，原RM重新解析后业务方法核验receipt。
5. TM决议前独立RR快照验证Begin、TCC类型1/Registered分支、Try金额93或193、Fence状态1和单Try动作，Undo为0、无TC行锁。二阶段后状态9/11，业务93/200，分支/锁/claim/Undo清零，保留每原分支终态Fence及对应Try+Confirm/Cancel记录。
6. 原Seata帧/实际交付、上下文前后字节、RR快照、业务/Fence物理同事务日志、SDK来源/制品、GNU来源和拥有者清理独立核验。离线反例拒绝丢失更新receipt、上下文错配、资源/分支/类型错误、Fence伪造、业务重放、动作缺失和分事务提交。

本项为正常TCC提交/回滚及原Fence同事务集成，不宣称原Fence API已保证所有业务回调幂等，也不覆盖空回滚/悬挂/重复/宕机组合、Java TCC或完整Phase5–7。若暴露产品缺陷，先保留实际失败，再按既有TDD规则修复。
