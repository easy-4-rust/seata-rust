# Phase 5：新 Go RM 从尚未补偿的持久 Undo 恢复

延续 RM 宕机/二阶段恢复验收，基线 `2e52c669dcf335498910df449b279129d066560e`。本组验证未执行的二阶段，使用既有 0007/0008 候选、原 Go AT 驱动和原 Undo；不修改 Rust TC、协议、Cargo 或数据库格式。

1. 双 GNU Rust 1.99/1.85、固定 Go SDK/Ubuntu/MySQL。原共享 TM/RM 进程执行 UPDATE 和原 Undo INSERT 同事务提交，原分支/锁登记完成，业务提交分支为 93、回滚分支为 193。
2. 透明桥接器扣留 TC→SDK 的首个二阶段请求（envelope=0，kind=3/5），原请求完整捕获而未交付。强杀前独立核对 TC 已持久决议/原分支/锁，原 log_status=0 Undo 和 context 与一阶段原字节完全相同；回滚业务仍为 193。
3. 强制终止实际 Windows Go 共享 TM/RM 进程，记录非零退出；对 Linux owner TC 容器 PID 1 发送 SIGKILL，记录 137/非 OOM。MySQL 保持存活。丢弃旧请求，同一 TC 容器/配置/库重启。
4. 每个事务启动同一二进制的全新 recover 进程、不同 PID、新运行目录。原 SDK 重新初始化，通过原 AT 驱动打开数据源并自动登记资源，不手工登记旧分支，不注入旧内存/缓存。phase 文件只供观察器读取 XID 查询终态，不能作为 Undo 或 RM 恢复来源。
5. 新进程只登记资源和查询原 GlobalStatus，没有 Begin、新分支或前向业务 UPDATE。TC 使用原 XID/branch/resource 重试，通过新连接交付原二阶段请求，原响应实际送达。
6. 回滚须实际读取 MySQL 中的原 Undo（SELECT … FOR UPDATE），执行一次反向 UPDATE 并在同一物理事务内删除 Undo、COMMIT；该连接不同于旧 prepare 进程的一阶段连接。提交只清理原 Undo，最终业务保持 93；回滚恢复 200。两者最终总 Undo=0，没有 GlobalFinished 插入，TC 分支/锁/claim 清零，状态 9/11，版本/回执连续。
7. 每版四个 SDK 进程、四条登记连接必须与原 XID/分支/方向一一对应。核对两旧进程强退、两新进程正常退出、两次 TC SIGKILL/同容器三代 ready、原请求未送达/新请求送达、SQL/源码/依赖/制品和自有清理。不得称 Windows RM 终止为 Linux RM SIGKILL，原 TM 随进程被杀，不能声称其返回 UnknownOutcome。
8. 离线证据反例应拒绝原 Undo 字节/摘要/业务状态不一致、伪造旧请求交付、重复补偿、缺失锁定 Undo 读取、补偿与 Undo 删除分离事务、额外防悬挂插入、恢复进程额外 Begin，以及 PID/进程/连接/XID 映射交换或复用。

本组是 TC 与共享 TM/RM 同时丢失、数据库存活的恢复；RM 单独宕机、补偿 SQL 执行中断、数据库同时丢失、COMMIT 确认丢失、多资源/端点、更多 SQL、混合 Undo、gRPC、完整 SDK 和 Phase 5–7 仍需各自证据。原 Go 现场 SHA-256 仅用于独立观察，不声称新增了其 Undo 持久摘要。
