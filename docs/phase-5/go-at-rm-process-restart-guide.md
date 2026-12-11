# TC 与 Go 共享 TM/RM 进程丢失后的恢复

2026-12-11 补充：[未补偿 Undo 的新 RM 回放](go-at-rm-pending-undo-guide.md)现有独立双版本证据；本页保留二阶段已执行后的冷进程重放范围。

对应 [实施契约](go-at-rm-process-restart-contract.md)，基线 `4efea3610219ba1acd21f918b03a376deb5f958e`。本轮覆盖原二阶段已经执行、响应未送达时，同时丢失 Linux TC 与 Windows Go 共享 TM/RM 进程；MySQL 持续运行。Rust 生产代码、Cargo 依赖、数据库结构、原 Undo 格式和既有 0007/0008 候选均未修改。

## 最终证据

[独立审计](evidence/go-at-rm-process-restart-20261211_122706_904fa0da/audit.json)核对 GNU Rust 1.99、1.85 两个现场：

- 每版两个原 XID，每个分别使用独立的 prepare 与 recover 进程；四个 PID 不同，运行相同摘要的 Go 二进制，运行目录各自新建。
- 原成功响应已完整捕获且未交付，独立观察到提交值 93/回滚值 200、原 Undo 已删除、TC 原决议/分支/锁仍在。旧 Go 进程被强制终止并实际非零退出，Linux TC 的 PID 1 被 SIGKILL，退出 137 且非 OOM。
- 同一 TC 容器/数据库重启后，新进程重新初始化原 SDK，通过原 AT 驱动打开数据源，原路径发送 TM/RM 登记。不还原旧进程内存/资源缓存，不手工登记旧分支。
- 新进程仅从旧 phase 文件读取 XID 供观察器查询原 GlobalStatus；文件未装入 RM，也不是 Undo 来源。恢复连接只出现原 TM/RM 登记和状态查询，没有 Begin、BranchRegister、BranchReport 或新的业务事务。
- 四个 SDK 进程与四条登记连接一一对应；各连接上的查询和回调必须属于声明方向的同一 XID/branch/resource。每版四次实际回调，两个旧成功响应被丢弃、两个新成功响应送达。
- 最终状态 9/11，TC 分支/锁/claim 清零。业务保持 93/200，每个前向 UPDATE 一次，反向补偿一次。重复回滚精确保留原 `GlobalFinished`：原 XID/branch，`log_status=1`，`rollback_info={}`，原 `json`/`None` context；没有人工删除该记录。
- 两次一阶段分别由不同进程执行，实际物理 MySQL 连接不同；每次业务 UPDATE 与原 Undo INSERT 在同一事务内提交。原 Undo 删除并提交后，才发生新进程的防悬挂插入并提交。

每版 339 个执行输入与最终文件一致，845 个上游文件仅包含既有两个明确候选差异，依赖文件和校验和保持；GNU ELF 复用的 602 个构建输入仍一致。既有 SDK [25 项目标回归/TDD](evidence/go-eof-reconnect-20261211_120529_21f41367/audit.json)复用，未在本轮重跑。双版本最终共四次 Linux TC SIGKILL、四个旧 Windows SDK 强制退出、四个新 SDK 正常退出、六个容器清理。

原 TM 与 RM 共享进程一起被杀，原在途调用没有返回结果。新进程确认原终态，不能把原调用描述成已经返回类型化 UnknownOutcome。mTLS 使用显式透明桥接，仍不代表原 Go SDK 原生 TLS。

## 反例与审查

每版十五项离线证据篡改均被拒绝，覆盖原帧/摘要/Undo/context、物理连接、缺失或重复补偿、错误防悬挂内容、旧响应假交付、丢失资源登记，以及相同旧新 PID、恢复连接额外 Begin、交换或重复恢复连接映射。

独立审查发现最初校验器仅核对消息类型，交换提交/回滚恢复连接仍会通过；实际 [反例 RED](evidence/go-at-rm-process-restart-20261211_122706_904fa0da/checker-connection-mapping-red.log)及当时源码保留。修复后强制进程/连接一一对应，并核对原 XID、回调方向/分支；十五项反例重新通过，复查无新增阻断项。反例是在复制的证据中修改，不是在线攻击或故障注入。

[清理回归](evidence/go-at-cleanup-regression-20261211_122731_718e9e95/result.json)将新 runner 加入实际 finally AST 的异常路径检查，三份 runner 均在传播源码漂移错误前调用停止钩子。该检查模拟进程停止，不代表实际 Docker 源码漂移注入；正常容器清理由实际现场独立核对。

[首轮 1.99 探索现场](evidence/go-at-rm-process-restart-20261211_122425_2381d0f1/result.json)保留最初运行事实。最终 fixture 将盘符校验提前至首次写文件之前，并移除 prepare 模式不应执行的旧观察器流程；最终源码一致性以本页顶部双版本审计为准。

## 执行与未完成范围

固定归档、Go/JDK、缓存镜像及原 GNU 构建现场须先存在，脚本不会自动安装工具：

```powershell
python tools/formal-source-junit/go_at_cleanup_regression.py
python tools/formal-source-junit/go_at_rm_process_restart.py 1.99 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_rm_process_restart.py 1.85 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_rm_restart_controls.py <1.99现场目录>
python tools/formal-source-junit/go_at_rm_restart_controls.py <1.85现场目录>
python tools/formal-source-junit/go_at_rm_restart_audit.py <EOF-TDD目录> <1.99现场目录> <1.85现场目录>
```

仍需验证新 RM 读取尚未补偿的原 Undo、RM 单独崩溃、补偿 SQL 执行中断、RM/DB 同时丢失、COMMIT 确认丢失、多资源/端点、更多 SQL、混合 Undo、gRPC、完整 SDK 和 Phase 5–7。Rust 生产未改，本轮没有重新执行完整 Rust 工作区；完整计划保持开放。
