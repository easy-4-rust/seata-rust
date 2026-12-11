# Phase 5：TC 与原 Go 共享 TM/RM 进程同时丢失

延续架构计划的 RM 宕机/资源恢复和二阶段响应丢失验收。基线为 `4efea3610219ba1acd21f918b03a376deb5f958e`，只使用既有 0007+0008 候选，不修改 Rust TC、协议或原 Undo 格式。

1. 双 GNU Rust 1.99/1.85、固定 Go SDK、固定 Ubuntu/MySQL 镜像。原共享 TM/RM 进程执行提交/回滚一阶段；UPDATE 与原 Undo 同事务提交。原二阶段成功响应完整捕获但未送达 TC；强杀前独立观察业务提交 93/回滚恢复 200，原 active Undo 已删除，TC 原分支/锁仍未释放。
2. 对 Linux TC 的 owner 容器 PID 1 执行 SIGKILL 并验证退出 137/非 OOM；同时强制终止实际 Windows Go 共享 TM/RM 进程并记录非零退出。不能把 Windows 进程终止称为 Linux RM SIGKILL。MySQL 保持运行。
3. 丢弃旧连接响应，同一 TC 容器/配置/数据库重启。启动相同 Go 二进制的全新进程，PID 不同，使用同一稳定身份和资源。新进程重新初始化原 SDK，通过原 AT 驱动打开数据源，原路径负责资源登记；不注入旧内存、客户端缓存或手工 RegisterResource/BranchRegister。
4. 新进程的恢复模式不得调用 Begin/业务 UPDATE。旧 phase 文件仅供观察器查询 XID/校对结果，不能装载到 RM 分支管理器或作为 Undo 来源。回调仍依靠数据库中的原状态及原 SDK。
5. TC 在新连接向同一 XID/branch/resource 重放回调，原响应送达；每分支前向 UPDATE 一次、回滚补偿一次。最终状态 9/11，TC 分支/锁/claim 清零；提交 Undo=0，重复回滚恰有一个原生 GlobalFinished（log_status=1、rollback_info 精确为 `{}`、原 context）。不人工清除防悬挂记录。
6. 两个事务分别使用自己的 prepare/recover 进程和空的运行目录，区分旧/新 SDK PID、登记帧、日志和退出状态；每版合计四个 Go 进程。原在途 TM 随进程被杀，不能声称原调用返回了 UnknownOutcome；新进程仅使用原 GlobalStatus 查询终态。
7. 源码/依赖/制品、执行输入、原请求/响应捕获与实际交付、同容器三代 ready、两次 SIGKILL、SDK PID/命令/旧非零及新正常退出、独立 SQL、重试记录和自有清理均须核验。离线篡改检查须拒绝伪造相同 PID、恢复模式偷偷 Begin、旧响应被交付、重复补偿或错误防悬挂记录。
8. 正常和源码完整性失败路径均须先清理自有进程/容器再传播错误。独立审查和受影响回归通过后方可宣称本组完成。

本组同时丢失 TC 和共享 TM/RM，数据库存活；不等同于 RM 单独崩溃、RM 补偿 SQL 执行到一半崩溃、RM/数据库同时丢失、COMMIT 确认丢失、原 Go 原生 TLS、gRPC、多资源/端点或完整 SDK/Phase 5–7 验收。
