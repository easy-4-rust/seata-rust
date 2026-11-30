# 正常 TCC 宿主：成功报告响应丢失后恢复

对应 [宿主合同](../../mysql-rm-host-tcc-contract.md) 的报告响应丢失验收。最终批次为 [20261201_000948_3ca90e21](20261201_000948_3ca90e21/result.json)：双 Rust 1.99/1.85、原 Linux Java TC 与 MySQL、delayed 模式，正常/强杀接管共四笔回滚事务、八分支、四次 Registered 报告、四份真实成功响应丢弃、两次 SIGKILL 接管。

复用既有 DynamicRule 规则，按同连接请求号关联原 TC 成功响应。代理不生成响应、不改字段，每笔只丢弃一次并关闭双向旧连接；新的正常宿主会话继续原协议。真实 TCP RED 证明旧透明代理仍会送达响应，GREEN 证明故障注入及下一连接原字节转发；这项组件检查不计 TC 事务。

每笔静态 Try 的 id=1/amount=7 提交；动态 Try 的 id=2/amount=7 在报告未知结果后回滚。TC 已保存 amount=9 和精确复合上下文，生产者保留原登记回执并返回 ContextReport/Rpc/UnknownOutcome，报告不重发。原 TM 只发一次 Rollback；正常宿主原分支、原日志完成静态取消与动态空回滚，Fence 分别为 Cancelled=3 和 Suspended=4。业务最终为空，原 TC 全局/分支/锁记录归零。

强杀场景在静态分支 Cancel 的真实 MySQL 行锁等待中观察 Pending，再发送 SIGKILL（137），新内核 PID 的正常宿主复用同一日志完成。动态分支可能已先完成空回滚；不能要求所有日志记录都是 Pending。独立核验原日志字节前缀、原上下文版本 0/1 和 SHA、原帧/回执身份、实际 SQL COMMIT/ROLLBACK、失效会话消失和 200/503/200/503/200 readiness。GNU 组件十项、只读探测会话六十二个通过。

六项重算摘要语义反例覆盖：成功响应实际送达、未知错误类型丢失、报告重发、旧参数回调、空回滚伪装普通取消、未确认 Try 被提交。失败副本保留于 E 盘；复核器可用 --controls 重跑。

首轮旧夹具对正确的 UnknownOutcome 使用 unwrap 而退出，见 [失败记录](20261201_000341_58823aa3/qualification.json)；修正测试后单笔正常运行通过。中间四笔矩阵通过后，补强原登记响应 branch ID 核对并重新执行最终矩阵。早期批次仅作诊断，不与最终四笔重复计数。一次 PowerShell 5 UTF-16 构建清单读取失败发生于容器创建前，现场在 diagnostics 下保留。

Windows 目标包两版各 22 passed / 0 failed / 5 ignored，Windows/GNU 相关严格 Clippy 通过。65 个跟踪容器（含诊断轮次）已清理并按 owner 标签独立复查为零，数据与失败现场保留。897 个生产 Rust/Cargo 文件与 78d7f4cd512fb906e91ad79e6e8f4574b3cde04b 一致，依赖及公开接口未变；本轮完整工作区、AT/XA 与 Windows 动态故障运行未重跑。

仓库根目录复核：

```powershell
python -B tools/formal-source-junit/verify_tcc_report_loss_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-report-loss/audit-20261201 --controls
```

范围限定为 delayed 报告响应丢失、Linux 明文/root 数据库和正常宿主回滚接管。报告取消/明确拒绝、immediate 报告故障、最小授权、TLS、长期负载、原 TC 数据库故障总门禁及完整 WP05/WP07/Phase4、Phase5–7 继续开放；全计划未完成。
