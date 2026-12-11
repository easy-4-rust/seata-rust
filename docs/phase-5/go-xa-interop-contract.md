# 原 Go XA RM 与独立 Rust TC

基线 `eb316c56345bccc524bf141a392bd3f471bb51c8`。延续架构计划 Phase5 Java/Go/Rust 客户端兼容，当前为 Brownfield 实际模式验收；不初始化规格工具，不修改已确认核心需求。

1. 双 GNU Rust1.99/1.85，固定 Go 845 文件来源，仅应用既有0007/0008隔离运输候选；不应用AT专用0009，不更改XA源码、Go依赖、Rust生产或持久格式。
2. 一个原Go TM/RM进程使用原 `SeataXAMySQLDriver`、原XAResourceManager及Getty共享登记，连接拥有者MySQL。显式mTLS桥接不改Seata字段。TC凭据仅授权同一稳定身份的XA资源。
3. 同一进程依次完成原全局commit及rollback，两个不同XID/分支。原UPDATE将订单1/2各减7，原 `tx.Commit()` 只执行XA END/PREPARE及阶段一报告，不能本地普通COMMIT或自动提交业务。
4. 独立观察者在TM决议前确认：TC Begin/PhaseOneDone分支，XA RECOVER CONVERT XID包含且仅包含原Go `xid-branch_id`，外部业务读仍为原值，Undo为0。禁止手工XA PREPARE/COMMIT/ROLLBACK、改写SQL或代替RM回答。
5. 释放原TM决议；commit经原BranchCommit回调提交到93，rollback经原BranchRollback回调回到200。各组全局状态9/11，XA RECOVER为空、分支/锁/claim清零、Undo为0。业务UPDATE各一次，最终XA动作由原SDK执行。
6. 保存原Seata请求/回执/回调、同进程登记与资源身份、每阶段RR一致性快照、物理XA恢复记录、MySQL执行日志、Go845文件及两个运输候选摘要、GNU制品来源、退出/清理事实，并独立解码核验。
7. 离线反例须拒绝XA分支类型变AT、身份或应用上下文变化、错误prepare标识、提前可见业务、缺少实际XA PREPARE/最终XA动作、普通COMMIT冒充XA、业务重放及错误终态。

本项只验收正常XA两阶段提交/回滚；原Go XA进程崩溃、数据库重启、TCC、Java XA、更多SQL、多资源及完整Phase5–7仍开放。不把SDK日志宣称或函数返回nil单独当作完成依据。
