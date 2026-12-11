# 新 Go RM 从未补偿的原 Undo 完成恢复

2026-12-11 补充：[TC 保持运行、RM 在反向 UPDATE 执行中丢失](go-at-rm-inflight-rollback-guide.md)已有独立双版本证据；本页仍描述二阶段尚未执行时 TC/RM 同时丢失的恢复。

对应 [契约](go-at-rm-pending-undo-contract.md)，基线 `2e52c669dcf335498910df449b279129d066560e`。本轮覆盖 TC 与共享 TM/RM 在二阶段执行前同时丢失，MySQL 持续运行；Rust TC、Cargo、协议/数据库格式、原 Go Undo 和既有 0007/0008 候选均未修改。

## 最终证据

[双版本独立审计](evidence/go-at-rm-pending-undo-20261211_123754_d436b86e/audit.json)覆盖 GNU Rust 1.99 和 1.85：

| 阶段 | 提交分支 | 回滚分支 |
|---|---|---|
| 一阶段提交 | 业务 93，原 Undo=1 | 业务 193，原 Undo=1 |
| 请求扣留及 TC/RM 被杀后 | 业务 93，Undo/context 原字节保持，原分支/锁仍在 | 业务仍为 193，Undo/context 原字节保持，原分支/锁仍在 |
| 新 RM 处理原分支后 | 业务 93，Undo=0，状态 9 | 业务恢复 200，Undo=0，状态 11 |

原二阶段请求（TC→SDK，envelope=0，kind=3/5）完整捕获而未送达。旧 Windows Go 共享 TM/RM 进程被强制终止、实际非零退出；Linux TC PID 1 被 SIGKILL，退出 137 且非 OOM。相同 TC 容器/配置/数据库重启后，同一 Go 二进制在全新运行目录启动 recover 进程，以不同 PID 重新初始化原 SDK、打开原数据源，原路径完成资源登记。

每版四个进程、四条完成 TM/RM 登记的连接与原 XID/分支/方向一一绑定。recover 模式仅登记和查询原 GlobalStatus，没有 Begin、新分支或前向业务 UPDATE；旧 phase 文件仅供观察器读取 XID，没有装入 RM，也不是 Undo 来源。原在途 TM 与 RM 一起被杀，没有返回值，不能称作已返回类型化 UnknownOutcome。

SQL 原日志独立证明：每个前向 UPDATE 与 Undo INSERT 在旧 prepare 连接的同一个本地事务内提交；新回滚连接读取原 Undo `FOR UPDATE`，执行一次反向 UPDATE，再删除原 Undo，在同一次 COMMIT 完成。锁定读取、补偿、删除及提交的事件顺序和线程 ID 都一致，且该线程不同于旧 prepare 的物理连接。原 Undo 的精确前后镜像、context 和 SHA-256 同时与一阶段、请求扣留及崩溃检查点核对。

与已执行分支重放场景不同，本组最终没有 GlobalFinished 插入，两分支的总 Undo 都为零，TC 分支/锁/claim 清零；每分支仅一次前向写入，回滚仅一次反向补偿。每版捕获四个原回调请求，其中旧两个未送达、新两个实际执行并收到原响应。

每版 339 个执行输入与最终文件一致，845 个原 SDK 文件仅含既有两个候选差异，依赖文件/模块校验和保持；GNU ELF 复用的 602 个构建输入仍一致。双版本共四次 TC SIGKILL、四个旧 Windows SDK 强退、四个新 SDK 正常退出、六个自有容器清理。既有 SDK [25 项目标回归/TDD](evidence/go-eof-reconnect-20261211_120529_21f41367/audit.json)复用而非重新执行。

## 时序、反例和审查

终止旧 SDK 时，TC 可以在 SIGKILL 前先感知连接关闭并持久化可重试状态。崩溃检查允许 Committing/CommitRetrying 或 Rollbacking/RollbackRetrying，以及对应的原分支待处理/可重试状态；版本至少为 4，所有回执仍须连续，原 Undo 和锁保持。未把崩溃版本固定为 4，也不允许提前终态来冒充完成。

[首轮探针](evidence/go-at-rm-pending-undo-20261211_123409_8fdc8201/result.json)实际恢复成功；原校验器固定崩溃状态/版本的假设失败，其 [日志](evidence/go-at-rm-pending-undo-20261211_123409_8fdc8201/checker-fixed-version-assumption.log)和当时源码保留。这是校验器时序假设错误，没有改 TC 行为或删除失败记录；最终采用上方双版本审计。

每版十七项离线复制证据反例被拒绝：原帧/摘要/Undo/context、物理连接、缺失或重复补偿、旧请求假交付、丢失登记、错误 kind、额外 GlobalFinished、相同 PID、恢复进程额外 Begin、交换/复用连接映射、缺失锁定 Undo 读取、Undo 删除脱离补偿事务。它们验证校验器，不是线上故障注入。

独立只读审查未发现新增阻断项。[四份 runner 的实际 finally AST 回归](evidence/go-at-cleanup-regression-20261211_123753_155f2593/result.json)全部通过，确认源码漂移异常先经过停止钩子再传播；停止钩子在该隔离测试中模拟，真实容器清理由运行现场另行核对。

## 执行入口和范围

固定归档、Go/JDK、缓存镜像和原 GNU 构建现场须先存在，脚本不自动安装或升级工具：

```powershell
python tools/formal-source-junit/go_at_cleanup_regression.py
python tools/formal-source-junit/go_at_rm_pending_undo_restart.py 1.99 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_rm_pending_undo_restart.py 1.85 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_rm_pending_undo_controls.py <1.99现场目录>
python tools/formal-source-junit/go_at_rm_pending_undo_controls.py <1.85现场目录>
python tools/formal-source-junit/go_at_rm_pending_undo_audit.py <EOF-TDD目录> <1.99现场目录> <1.85现场目录>
```

mTLS 使用显式透明桥接，Windows RM 强退不等于 Linux RM SIGKILL。RM 单独宕机、补偿 SQL 执行中断、数据库同时丢失、COMMIT 确认丢失、多资源/端点、更多 SQL、混合 Undo、gRPC、完整 SDK 和 Phase 5–7 继续开放。本组 Go SHA-256 仍是独立观察，没有新增其持久摘要；Rust 生产未改，本轮未重跑完整 Rust 工作区，完整计划未完成。
