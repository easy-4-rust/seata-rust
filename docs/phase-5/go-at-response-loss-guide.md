# Go AT 二阶段响应丢失后的幂等恢复

对应 [响应丢失契约](go-at-response-loss-contract.md)及架构计划第 9.2 节。生产基线为 `589e7e0eca0b2a801a372f3108b56390157a3eeb`。本次不修改 Rust TC、数据库格式、Cargo 依赖或 Go SDK 候选，仅扩展真实故障验证，并修复两份取证脚本的异常清理顺序。

## 最终现场

[双版本独立审计](evidence/go-at-linux-tc-response-loss-20261211_121638_96b9be32/audit.json)覆盖 GNU Rust 1.99 和 1.85。每版同一个 Go RM 进程、同一 MySQL、同一 TC 容器经历提交和回滚各一次真正的 Linux PID 1 SIGKILL，退出 137 且非 OOM，随后同容器重启。

| 检查点 | 提交分支 | 回滚分支 |
|---|---|---|
| 一阶段 | 业务 93，原 Undo=1 | 业务 193，原 Undo=1 |
| 扣留原成功响应，强杀前 | 业务 93，原 Undo 已删除，TC 决议/分支/锁仍在 | 业务已恢复 200，原 Undo 已删除，TC 决议/分支/锁仍在 |
| 同分支回调再次执行后 | 业务仍为 93，Undo=0 | 业务仍为 200，恰有一个 GlobalFinished 防悬挂记录 |
| 最终 TC 状态 | 9，分支/锁/claim 清零 | 11，分支/锁/claim 清零 |

新桥接器只扣留 SDK→TC 的原生成功响应（envelope=1，kind=4/6）。对应请求已送达，原响应完整捕获而未送达；原 RM 的 SQL 和 Undo 清理也在强杀前独立观察到。TC 重启后以同一 XID/branch/resource 在新连接重复回调，原成功响应实际交付。每版观察到四次回调、两个被丢弃旧响应、两个已交付新响应，三条完成原 TM/RM 登记的连接及五次桥接连接。

原 Go 的缺失 Undo 回滚路径会写入 `log_status=1` 防悬挂记录。现场保留原分支 ID、XID，`rollback_info` 精确为原 JSON parser 默认的 `{}`，context 是原 `json`/`None` 参数。不能把该记录误当成未执行的 Undo，也不能人工删除来满足总记录数为零；最终 active Undo=0。该记录后续生命周期的完整验收不包含在本组。

SQL 原日志独立核对：每分支仅一次前向业务 UPDATE，两次本地事务复用同一物理连接，业务 UPDATE 与原 Undo INSERT 同事务提交；回滚只有一次反向 UPDATE，随后删除原 Undo 并提交，之后重复回滚才插入并提交 GlobalFinished。TC 持久 payload SHA-256、连续回执和关闭的重试记录均核对。

每版 339 个执行输入与最终文件一致；845 个原 SDK 文件仅包含既有 0007/0008 两个明确差异，依赖文件和校验和保持，GNU ELF 复用的 602 个构建输入仍一致。SDK 候选的 [25 项 TDD/目标回归证明](evidence/go-eof-reconnect-20261211_120529_21f41367/audit.json)复用，未在本轮重新执行；不能称作未修改原 Go 上游通过。原 TM 在途 end 请求实际超时，回滚错误保留原业务失败文本和原 `errors.Is` 身份丢失行为，之后只查询原 XID 终态。

## 校验器和清理回归

每版十一项离线证据篡改均被拒绝，包括错误回调分支、持久摘要、连贯篡改的 Undo、重复 context 键、Undo 换物理连接、缺失或重复补偿、旧响应伪装成已交付、缺失资源重登记、错误故障消息类型及错误 GlobalFinished 内容。这些是复制证据的校验器测试，不是线上攻击/故障注入。

扩展反例时，新校验器先遗漏了故障记录的 kind 核对、同一事务内重复补偿的计数，实际失败日志及执行时校验器源分别保留为首轮目录下的 [kind 红灯](evidence/go-at-linux-tc-response-loss-20261211_121034_190eeabb/checker-wrong-gate-red.log)、[重复补偿红灯](evidence/go-at-linux-tc-response-loss-20261211_121034_190eeabb/checker-duplicate-compensation-red.log)。最终校验器核对故障记录和原帧一致，并统计实际 SQL 执行事件，十一项反例重新通过。

独立审查发现新旧两份 Linux runner 的 `finally` 会在源码漂移时先抛异常而跳过清理。执行实际 finally AST 的隔离回归先 [RED](evidence/go-at-cleanup-regression-20261211_121622_8de4b3a6/result.json)，修复后 [GREEN](evidence/go-at-cleanup-regression-20261211_121638_08f56fb2/result.json)：保存完整性错误，执行停止钩子及后续清理，再传播原错误。该隔离回归模拟停止钩子，没有启动容器，不等同于真实 Docker 源码漂移故障注入。

清理修复后重跑两个场景×两个 Rust 版本：[此前请求未送达场景](evidence/go-at-linux-tc-crash-20261211_121638_a361e906/audit.json)继续通过，新增响应丢失场景也通过；最终四组实际运行共八次 SIGKILL、十二个自有容器清理。审查复查无新增阻断项。首轮 [1.99](evidence/go-at-linux-tc-response-loss-20261211_121034_190eeabb/result.json)和 [1.85](evidence/go-at-linux-tc-response-loss-20261211_121120_34bba16b/result.json)保留修复前脚本的运行事实；最终源码一致性以本页顶部审计为准。

## 运行入口

固定归档、Go/JDK、缓存镜像及原 GNU 构建现场须先存在；不自动安装工具。`<EOF-TDD目录>` 为已通过独立审计的既有 0007+0008 证明：

```powershell
python tools/formal-source-junit/go_at_cleanup_regression.py
python tools/formal-source-junit/go_at_linux_tc_response_loss.py 1.99 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_linux_tc_response_loss.py 1.85 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_response_loss_controls.py <1.99现场目录>
python tools/formal-source-junit/go_at_response_loss_controls.py <1.85现场目录>
python tools/formal-source-junit/go_at_response_loss_audit.py <EOF-TDD目录> <1.99现场目录> <1.85现场目录>
```

mTLS 仍使用显式透明桥接，不代表原 SDK 原生 TLS。RM/DB 同时崩溃、数据库 COMMIT 确认丢失、多资源/端点并发、更多 SQL、混合 Java/Go Undo、gRPC、完整 SDK 及 Phase 5–7 继续开放。Rust 生产未改，本轮未重跑完整 Rust 工作区；完整计划未完成。
