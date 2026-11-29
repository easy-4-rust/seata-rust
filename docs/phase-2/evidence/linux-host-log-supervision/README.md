# 正常 RM 进程自动监督日志容量故障

对应 [日志任务监督契约](../../../phase-1/mysql-rm-host-log-supervision-contract.md)，延续 WP07。生产修改为 HostLog::wait_failure 与可执行入口的启动/运行等待；不改协议、Undo、SQL、迁移、依赖锁或默认实验提交门槛。

## 旧实现的实际失败

[Rust 1.99 红色对照](20261130_055934_39ddce01/result.json)使用正常宿主二进制和原 Java TC，提交、回滚方向均实际触发 1 字节文件容量限制。文件为空、日志 closed 丢弃计数已增长时，宿主仍 ready 且两次独立观测为同一存活内核 PID；只有控制器发送 SIGTERM，才以 structured_log_shutdown/退出 1 结束。该现场的控制器 result=passed 表示预期红色对照与原事务后续恢复完成，不表示自动监督通过。

原实现源码快照与原 ELF 摘要/保留副本记录在其 audit，完整旧代码核验在改写生产代码前执行。[当前归档复核](audit/old-red-validation.json)再次检查原摘要、旧源码、原始指标、存活记录与实际手动信号，不用新二进制冒充旧执行。

## 新实现与真实结果

HostLog::wait_failure 等待同一 sink 任务，取消等待不取消或重建任务。正常入口同时等待原停止源与日志失败；未启用日志时该来源永久 Pending。意外结束返回固定 structured_log_worker 和独立 structured_logs_cleanup_failed，随后执行原业务/探针/数据库关闭以及日志最终收尾，不输出 clean stopped，不自动重开或重放。

最终 [Rust 1.99](20261130_060457_adf937e1/result.json) 与 [Rust 1.85](20261130_060508_f236c054/result.json) 各完成提交、回滚两笔原全局事务，共四笔；每笔增加一个容量受限的正常宿主过程：

1. 第一宿主写入 Pending 后 SIGKILL 137；生产者确认原日志仍为 Pending，并改写原 Undo 的空格。
2. 原 MySQL 行锁先阻止新回调产生正式日志。容量宿主使用原分支日志、1 字节日志上限，以真实非 root/零 capabilities/只读配置身份启动；控制器保存内核 PID、ready、零 accepted 及原 Pending，再释放行锁。
3. 正式回调使文件任务容量失败。**四个容量宿主均无外部停止信号而退出 1**，诊断为 structured_log_worker；客户端、数据库、指标清理标志均为 false，日志失败标志为 true。实际监听关闭、数据库会话消失、文件为空且权限 0600；分支日志与原 Pending 完全相同，业务仍为 11，Undo 仍为原改写字节，原 SHA/控制终态未推进。
4. 第三宿主使用新日志文件路径、续期证书和原分支日志继续；改写 Undo 的回调仍拒绝。恢复原字节及撤权/授权演练后，同一 XID/BranchId 完成，readiness 从实际 503 恢复 200；SIGTERM 0、日志同步、原 Java Undo parser 通过。

每版实际六个正常宿主均通过 OS 隔离，24 次受限写拒绝、6 次日志写探针；三个受限数据库账号的 50 次权限拒绝继续通过。每版记录 13 个已认证 TLS 会话、65 次拒绝；四个实际 RM 登记分别绑定生产者、首宿主、容量宿主、后继宿主，不能将额外 TLS 连接猜作另一登记身份。原 TC Begin/End/BranchRegister 仍各一次，后继宿主提交/回滚失败回调为 20/4 次，其后各一次成功。

两版正常后继宿主各 137 条正式日志与最终同步报告一致，共 274 条。容量宿主的失败不冒充同步成功，也不推断任意事务已经提交或回滚。

## 检查和复验

Windows 双 Rust 宿主各 **10 passed / 1 ignored**；父测试实际执行五个独立子进程，其中新增取消一次 wait_failure 后继续观察原任务，并验证最终 finish 保留原 worker 错误。宿主 Windows/GNU 两版全目标严格 Clippy、GNU 原生产者目标严格 Clippy 通过；未重跑或重新宣称全工作区数量。既有 transport 检查明确复用一次执行。

各最终现场 audit/independent-validation.json 独立检查原帧、配置/内核 PID、实际进程退出/无停止命令、关闭监听与会话、原文件及数据库状态、同分支恢复。[八项证据反例](audit/negative-controls.json)先验证 D 盘副本通过，再重算 catalog 后增加外部 SIGTERM、替换 worker 阶段、伪造 clean stopped、推进终态、改写 Undo/Pending、替换 PID 或伪造文件写入，全部拒绝。最终摘要见 [索引](audit/final-catalogs.json)；各核验 JSON 内 catalog_sha256 为加入最终审计前的输入摘要。

早期夹具将同一 MySQL 管理连接同时借给两个事务，产生的两次 Rust 借用编译失败保存在 audit；改用独立管理连接后执行上述真实红绿现场，没有放宽 Rust 检查。

```powershell
python -B tools/formal-source-junit/validate_linux_host_log_supervision.py docs/phase-2/evidence/linux-host-log-supervision/20261130_060457_adf937e1
python -B tools/formal-source-junit/validate_linux_host_log_supervision.py docs/phase-2/evidence/linux-host-log-supervision/20261130_060508_f236c054
python -B tools/formal-source-junit/linux_rm_host_recovery.py --log-capacity-probe --structured-logs --least-privilege --isolated-host --tc-mtls --database-tls --version 1.85 --build-json <三目标构建.jsonl> --build-log <构建.log>
```

所有本次容器已移除，工具/缓存/私钥仅 D/E。选定运行期容量故障已取得正常进程证据；启动中输出故障的专项清理验证、阻塞 I/O、轮转留存、远端采集、长期负载及完整 WP05–07/Phase 5–7 继续开放。观察到文件任务失败不代表任何未知事务结果已确定。
