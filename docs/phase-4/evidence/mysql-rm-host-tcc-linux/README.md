# Linux TCC 宿主及 AT/XA 回归

当前合格 TCC 包为 [20261130_225851_9c84f351](20261130_225851_9c84f351/result.json)，对应[显式业务绑定契约](../../mysql-rm-host-tcc-contract.md)。两版 GNU ELF 在固定 Ubuntu 容器中运行，原 Java TC 和 MySQL 也在 Linux；Windows 控制器及透明记录器保存原字节，不替代业务回调。

| 当前合格范围 | 原 TC 全局事务 | 独立证据 |
|---|---:|---|
| TCC：双 Rust × 提交/回滚 × 正常/接管 | 8 | [16 分支、4 次强杀、32 次 readiness 切换](20261130_225851_9c84f351/result.json) |
| AT：Rust 1.99 提交/回滚及 Undo 恢复 | 2 | [固定 ELF 宿主](../../../phase-2/evidence/linux-rm-host-recovery/20261130_225901_fd8aebff/result.json) |
| AT：Rust 1.85 提交/回滚及 Undo 恢复 | 2 | [固定 ELF 宿主](../../../phase-2/evidence/linux-rm-host-recovery/20261130_225911_b92ee3bd/result.json) |
| XA：双 Rust × 提交/回滚 × 正常/接管 | 8 | [原 Prepared/分支收敛](../xa-linux-normal-host/20261130_225052_0d7d0444/result.json) |

TCC 每笔事务包含两个不同动作，一个静态动作和一个启用上下文协议的动作。生产者完成原 Try 后关闭 RM，真实 `MySqlRmHost::start_tcc` 接收回调；动作只使用正式 `TccTransaction`。原 XID、分支、参数、上下文版本 0 与 SHA-256、Fence、业务结果及原日志均独立核对。这里没有在 Try 中修改并报告新的上下文值，不能据此宣称动态更新报告的宿主验收完成。

四次恢复先持有原业务行锁，观察文件 Pending 和真实 MySQL DML 行锁等待，再执行 SIGKILL。独立快照确认被杀时业务仍为原 Try 值、两个 Fence 仍为 Tried；新内核 PID 的宿主打开同一日志，原 Pending 后追加 Completed，原 TC 完成同一分支。日志中的被杀 DML 是未提交尝试；验证器按原会话 BEGIN/COMMIT 区分它与实际提交，要求每笔全局事务恰好两次 Try 提交、两次二阶段业务提交，不把重试尝试计成重复生效。

GNU 另实际运行十项组件测试：名称/广告边界、零 I/O 拒绝、模式解析、六类绑定结构损坏、真实元数据等待取消和整体超时。62 个探测会话均有 BEGIN/ROLLBACK，无业务 DML、COMMIT 或 XA。两个工具链共四个失败会话采用硬关闭而非协议 Quit；测试中的独立连接在数据源关闭前确认原会话消失，控制器另查询原 ID 均为零。正常会话仍要求 Quit，不取消全部 ROLLBACK 检查。

业务宿主为 UID/GID 65532、只读根、无 capabilities、no-new-privileges；原始 Docker 状态、内核 PID、SIGKILL 137、挂载、原报文及实际 ELF 均保留。23 项重算目录摘要的语义篡改全部拒绝，涵盖身份/隔离、有效 CRC 的错误日志、上下文摘要、重放 Begin、将被杀尝试冒充提交、未回滚探测和残留原会话。

```powershell
python -B tools/formal-source-junit/validate_tcc_linux_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-linux/audit-20261130 --controls
```

[联合记录](audit-20261130/increment.json)绑定上述二十笔原 TC 事务，实际调用各模式的独立验证器。[897 个生产 Rust/Cargo 文件](audit-20261130/production-source-equality.json)与基线提交相同，未改生产实现、依赖、Java Undo 或默认有变化 COMMIT 策略。GNU 两版相关严格检查通过，Windows 两版各三项模式/预检及相关严格检查通过；完整工作区本轮未重跑。AT 写入器继续显式使用既有测试特性，正常宿主不启用实验 COMMIT。

诊断包全部保留且不计入合格矩阵：首轮完成标记/进程终态的观察竞态、停止状态文件重名覆盖、把协议 Quit 当作硬关闭判据、把阻塞后回滚的 DML 当作效果，以及旧 AT 运行器直接挂载可变 Cargo 产物。AT 运行器现于启动前保存原 ELF，八个实际宿主均只读挂载独立副本，随后重新完成四笔回归。GNU 跨版本 sysroot 环境串用和 Unix 测试 `expect_used` 的真实静态失败也在联合记录中保留；不把它们冒充生产行为反例。原数据库目录和执行程序保留在 E 盘；160 个跟踪的自有容器（含诊断轮次）已清理并独立复查为零。

本轮使用显式回环明文与自有 root 数据库账号，不代表 TCC 最小授权、双 TLS、动态上下文更新、任意动作或长期负载验收。XA 的 `unmodified_TC_gate_passed: false` 继续保留，其数据库故障总门禁未被正常/宿主接管回归替代。完整 WP05/WP07/Phase4、Phase5–7 和全计划仍开放。
