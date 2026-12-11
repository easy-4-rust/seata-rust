# Go AT 的 TC 强杀恢复与 EOF 重连候选

2026-12-11 补充：取证脚本的源码完整性异常会提前阻断 finally 清理，现已先保存异常、完成清理再传播；[实际 finally AST 回归](evidence/go-at-cleanup-regression-20261211_121638_08f56fb2/result.json)先红后绿，修复后双版本重新执行。顶部最终审计链接已更新；此前运行记录仍保留于对应提交和目录。[二阶段响应丢失](go-at-response-loss-guide.md)另有独立场景证据。

本增量对应 [TC 强杀契约](go-at-tc-crash-contract.md)和 [EOF 重连契约](go-eof-reconnect-contract.md)。Rust TC 生产代码、Cargo 依赖、数据库格式及原 Java/Go Undo 格式均未修改；SDK 固定来源为 `82570d905919c1c66bb025a3a5979f25390de498`，运行组合显式应用 0007 和 0008，不代表未修改的上游 SDK 已通过。

## 最终验证

- [TDD 与源码独立核验](evidence/go-eof-reconnect-20261211_120529_21f41367/audit.json)：0007 基线在真实回环 TCP EOF 后不能重建端点，0008 转绿；25 项目标回归通过，包括重复关闭、删除端点、旧 entry、活跃替代 session、重连间隔及原注册表/future 测试。未宣称完整 Go 测试集通过。
- [双版本独立审计](evidence/go-at-linux-tc-crash-20261211_121638_a361e906/audit.json)：Rust 1.99、1.85 各持有同一 Go RM 进程和业务数据库，分别在提交/回滚决议已持久化、回调尚未送达时，对 Linux PID 1 执行 SIGKILL，观察退出 137 且非 OOM，再启动同一容器。
- 每版两个原 XID 和分支继续完成；旧回调被丢弃，新连接自动发送原 TM/RM 登记并接收同一分支回调。每版实际三条完成登记的连接、五次桥接连接；没有手工重登记、重新 Begin 或把 EOF 改成 RST。
- 每版提交金额 100→93→93，回滚 200→193→200。崩溃时版本为 4，Undo/分支/锁保留；恢复最终版本均至少为 7，随实际路由重试次数增长，状态 9、11，Undo/分支/锁清零。回执版本连续，持久 payload SHA-256 独立核对。
- 原 SQL 日志证明业务 UPDATE 与 Undo INSERT 同一事务提交，两次业务事务实际复用同一物理连接；回滚只观察到一次反向 UPDATE。每版八项离线篡改证据被校验器拒绝，这些检查不是线上故障注入。
- 两版各 339 个执行输入与当前文件一致，845 个 SDK 文件中仅两个明确候选文件不同，go.mod/go.sum 及依赖校验和不变。GNU ELF 复用的 602 个构建输入仍一致。四次 SIGKILL、六个容器的创建/清理均有现场记录。

## 候选实现

0008 只修改 Go `SessionManager`：建立 session 时记录所属客户端 entry；关闭后在独立 goroutine 中检查端点和代际，关闭旧客户端，遵守原配置的重连间隔，再建立新客户端。非正数配置沿用固定 Getty 的 300ms 默认值；冷却期间保留已关闭 entry 占位，防止注册表刷新绕过间隔，并拒绝已关闭 owner 的迟到 session。SDK 自有 owner 表不依赖 Getty 的私有属性。已有同 owner 活跃 session 时保留它；旧 entry 关闭不能删除新 entry；重复释放不重复扣减 session 数量。

Getty 原依赖在 EOF 时关闭内部自动重连，而 SDK 保留旧客户端槽位，因此原上游无法完成该现场。0008 的依赖是 0007 的精确摘要；两者均为本仓库维护的独立候选，未向上游发布或宣称已合并。

原 TM 的 end 调用实际超时，错误按原样保留；恢复成功后只通过原 GlobalStatus 查询确认结果。回滚错误文本含原业务失败，但原 SDK 的格式化错误不保留 `errors.Is` 身份，现场 `has_business_error=false`。本增量没有把它包装成 Rust 的 UnknownOutcome，也没有修改原错误 API。

## 保留的失败和探索现场

| 现场 | 含义 |
|---|---|
| [原 EOF 故障](evidence/go-at-linux-tc-crash-20261211_113244_f791efab/failure.json) | 原持久化状态保留，但无 RM 重连，恢复无法完成。 |
| [首个测试假通过](evidence/go-eof-reconnect-20261211_115018_83253366/failure.json) | EOF 恰逢初次连接循环；加入稳定期后真实基线转红，不计作有效 RED。 |
| [有效基线 RED](evidence/go-eof-reconnect-20261211_115043_4083d5e7/result.json) | 建连循环稳定后，原 EOF 不能重建。 |
| [第一版候选](evidence/go-eof-reconnect-20261211_115137_1ab44199/result.json)及[目标回归](evidence/go-eof-reconnect-20261211_115307_19b80454/result.json) | 初版可重连，但尚无节奏保护；不是最终候选证明。 |
| [第一版 Linux 恢复](evidence/go-at-linux-tc-crash-20261211_115342_505b2ba5/bridge/wire/bridge.txt) | 分支恢复成功，但发生 1,799 次连接，必须修订。 |
| [第一版 1.85 现场](evidence/go-at-linux-tc-crash-20261211_115457_545782a8/failure.json) | 两分支已执行，结束前候选输入发生变化，输入一致性门禁拒绝；保留清理记录，不作为最终验收。 |
| [节奏保护 RED](evidence/go-eof-reconnect-20261211_115533_8cd864f7/failure.json) | 明确复现客户端重建绕过配置间隔，最终候选修复后才重新跑双版本。 |

[独立审查后的回归红灯](evidence/go-eof-reconnect-20261211_120445_2d6cd960/failure.json)补充暴露默认/负数间隔、冷却期注册表刷新及关闭 owner 迟到 session 三类缺陷；最终候选修复并通过复查。此前 [1.99 中间重跑](evidence/go-at-linux-tc-crash-20261211_120225_11d6f280/failure.json)在读取 Go 正在写入的 JSON 时遇到 Windows 共享冲突，现有 55 秒取证期限内增加 PermissionError 重试；[1.85 中间重跑](evidence/go-at-linux-tc-crash-20261211_120225_bfd5d57b/result.json)及[首次正数间隔现场](evidence/go-at-linux-tc-crash-20261211_115634_34839eac/result.json)保留旧版本记录，不作为最终源码一致性的证明。最终证据仅使用上方链接的审计目录。

各现场 ZIP 保留执行时输入，探索现场中的旧候选摘要与当前候选不同，不能混为最终版本。

## 执行入口和范围

从仓库根目录执行，所需固定归档、Go/JDK、缓存镜像及 GNU 构建现场须先存在；脚本不会安装或升级工具：

```powershell
python tools/formal-source-junit/go_eof_reconnect_candidate.py
python tools/formal-source-junit/go_eof_reconnect_audit.py <EOF-TDD目录>
python tools/formal-source-junit/go_at_linux_tc_crash.py 1.99 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_linux_tc_crash.py 1.85 <0007-TDD目录> <EOF-TDD目录>
python tools/formal-source-junit/go_at_tc_crash_controls.py <1.99现场目录>
python tools/formal-source-junit/go_at_tc_crash_controls.py <1.85现场目录>
python tools/formal-source-junit/go_at_tc_crash_audit.py <EOF-TDD目录> <1.99现场目录> <1.85现场目录>
```

mTLS 由显式透明桥接实现，不代表原 Go SDK 原生 TLS。当前只覆盖 TC 独立崩溃且回调未送达；RM/数据库同时崩溃、回调已执行但响应丢失、COMMIT 确认丢失、多端点并发注册表变化、更多 SQL、混合 Java/Go Undo、gRPC、完整 SDK、Phase 6–7 与全计划继续开放。Rust 未改，本增量未重跑完整 Rust 工作区，不能把既有回归记录算作本次重新执行。
