# Phase 5：原 RM 补偿 UPDATE 执行等待中宕机

对应架构计划的“Rollback 执行中宕机”“RM 重连/恢复”，基线 `7841d65a6ee90d2eaaf8d10234ff96ebf42ec218`。TC、MySQL 持续运行，只终止 Windows Go 共享 TM/RM 进程。原驱动、原 Undo、既有 0007/0008 候选及 Rust 生产保持。

1. 双 GNU Rust 1.99/1.85。原 prepare 进程创建一个回滚事务，业务订单 2 从 200 更新为 193，与原 Undo INSERT 同事务提交；订单 1 保持 100。TC 原 XID/分支/锁登记完成。
2. 一阶段结束后安装自有测试 BEFORE UPDATE 触发器，只在订单 2 从 193 恢复 200 的反向 UPDATE 内等待测试命名锁，取得后立即释放；触发器不改业务值、不提交事务。独立会话持有该命名锁。原 Rollback 请求通过透明桥接实际送达 RM，不扣留原帧。必须观察 performance_schema.metadata_locks 的命名锁 PENDING/GRANTED 关系，原 RM 的 SQL 执行信息/原 SQL 日志指向反向 UPDATE，且该事务已持有订单和原 undo_log 的授予行锁。不能用补偿前镜像 SELECT 被阻塞来冒充 UPDATE 中断。
3. 核对数据库线程/事务、原 SQL、请求交付、Undo/context 原字节、一阶段业务值和 TC 未完成状态后，强制终止该实际 Windows Go 进程并记录非零退出。保持 TC 容器/宿主 PID/StartedAt 不变，不向 TC 发送 SIGKILL、不重启 TC。
4. 只释放自有 blocker 的 SQL 会话；数据库可在锁释放后完成旧语句，再因连接断开回滚未提交事务。须等旧 RM 数据库线程消失，独立确认业务仍为 193、原 Undo/context 完整、TC 分支/锁未释放。不能把旧未提交 SQL 尝试算作一次已提交补偿。
5. 启动相同二进制的全新 recover 进程、不同 PID、新运行目录。原 SDK 重新打开数据源并自动登记资源；没有 Begin、新分支或旧内存/缓存恢复。旧 phase 文件只供观察器读 XID，不作为 Undo 来源。保持运行的 TC 向新连接重试同一原分支。
6. 新进程从原 Undo FOR UPDATE 读取，执行反向 UPDATE、删除 Undo 并在同一物理事务 COMMIT。SQL 日志应有旧/新两次 UPDATE 尝试，旧线程没有对应 COMMIT/Undo 删除，新线程仅一次成功提交。新线程不同于旧被阻塞线程。最终订单 1=100、订单 2=200，总 Undo=0，无 GlobalFinished 插入，TC 状态 11、分支/锁/claim 清零。
7. 对运行中 TC 的持久快照须使用同一观察事务的重复读一致性快照，保持全局/版本/分支/回执/锁/业务之间一致，不能由六次独立查询拼接版本。原快照输出与派生检查文件须可交叉核对。
8. 独立核对固定来源/制品/执行输入、两进程与两登记连接/原 XID 的绑定、真实锁等待与旧线程消失、TC 全程运行与一次 ready/正常停止、旧非零/新正常退出、原 SQL 和自有容器/进程/SQL blocker 清理。离线反例须拒绝伪造等待者/持有者、缺失 Undo 授予锁、旧线程 COMMIT、额外成功补偿、恢复 Begin、交换 PID/连接或破坏快照一致性。

原 TM 随共享进程被杀，没有返回值，不声称返回类型化 UnknownOutcome。Windows RM 强退不等于 Linux RM SIGKILL。数据库同时宕机、COMMIT 确认丢失、多资源/端点、更多 SQL、混合 Undo、gRPC、完整 SDK 和 Phase 5–7 保持各自验收门禁。Go SHA-256 仍只用于独立观察。
