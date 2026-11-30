# 正常 TCC 宿主：立即/延迟报告丢失与取消

对应 [宿主合同](../../mysql-rm-host-tcc-contract.md) 的“立即报告与等待响应期间取消”。四种组合均使用 Rust 1.99/1.85、原 Linux Java TC、真实 MySQL、正常宿主以及同日志强杀接管，完成独立核验。

| 报告策略 | 故障边界 | 证据 | 全局事务 | 强杀接管 |
|---|---|---|---:|---:|
| delayed | report_lost | [20261201_002020_f0492944](20261201_002020_f0492944/result.json) | 4 | 2 |
| delayed | report_cancel | [20261201_002238_f863f334](20261201_002238_f863f334/result.json) | 4 | 2 |
| immediate | report_lost | [20261201_002456_29524600](20261201_002456_29524600/result.json) | 4 | 2 |
| immediate | report_cancel | [20261201_002709_359ed334](20261201_002709_359ed334/result.json) | 4 | 2 |

合计 16 笔回滚事务、32 分支、16 次 Registered 报告、16 份原成功响应丢弃、8 次等待期间取消和 8 次真实业务锁等待强杀接管。四个运行批次合计执行 40 次 GNU 组件检查、248 个只读探测会话和 64 次 readiness 切换；不是 40 种不同组件测试。24 项重算摘要语义反例全部拒绝。

报告丢失路径继续要求 ContextReport/Rpc/UnknownOutcome，保留正式原回执且不重发报告。取消路径先获得正式登记回执，再启动 Try；代理仅在收到原 TC 与请求号匹配的成功响应后持有原帧。控制器独立观察 TC 已保存新上下文、动态 Try 尚未提交、原业务会话 ID，再发出取消标记。生产者 abort 并 await 任务，控制器观察该原连接实际退休后才释放原帧，由代理丢弃并关闭旧会话；取消不冒充已收到未知结果错误。

两种报告策略在故障边界都只保留版本 0/1。动态 Try 原参数为 amount=7，TC 已收到 amount=9、精确数字和 Java util 的复合值 JSON 字符串；immediate 也不能继续第二次报告或最终 final 变更。原文件日志、Fence 身份与回执仍保留原登记参数，TC Cancel 回调携带最新参数。静态 Try 提交后由业务 Cancel 清理；动态 Try 不提交，宿主同一分支最终为空回滚 Suspended=4，静态分支为 Cancelled=3，业务为空且原 TC 全局/分支/锁记录归零。

强杀时独立观察真实 MySQL 行锁等待、Pending 日志与会话，SIGKILL=137 后由不同内核 PID 的正常宿主复用原日志完成。动态空回滚可能已先完成，保留并核对原日志字节前缀。原帧、登记响应 branch ID、上下文每版 SHA、实际业务事务 COMMIT/ROLLBACK、取消连接退休和强杀连接消失均经独立检查。

每批六项反例覆盖成功响应被送达、故障结果分类丢失、报告重放、旧参数回调、空回滚伪装普通取消、未确认 Try 被提交。所有反例重算外层摘要，按语义拒绝；副本保留于 E 盘，汇总器的 --controls 可重新检查。

真实 TCP 组件检查经历 RED/GREEN：旧代理缺少取消等待控制入口，扩展后两个测试均通过，包括持有真实帧直到显式释放、释放后丢弃，以及下一连接原字节转发。这是故障夹具能力补齐，不宣称生产事务引擎原先存在对应缺陷。[单版本预跑](20261201_001745_59f6f095/qualification.json) 保留为诊断，不计最终 16 笔。

最后一批真实事务完成并正向核验后，控制器在复制反例证据时遇到 E 盘空间不足。原运行结果和现场保留；确认 owner 容器为零后，以 NTFS 压缩自有不可变产物释放空间，未删除数据或重跑事务。随后独立重核正向结果并完整补跑该组六个反例。[中断与恢复记录](audit-20261201/post-runtime-recovery.json) 明确不把整个控制器进程标成成功；最终结论来自逐包和汇总验证。

Windows 目标包两版各 22 passed / 0 failed / 5 ignored，相关 Windows/GNU 严格 Clippy 通过。897 个生产 Rust、Cargo 清单及工作区锁文件与 8b7067bac7c48744c9876f9b0b2e90354bd2dbd8 相同；验证器对照 Git 原对象核对完整清单与当前字节。未改变依赖或公开 API。102 个跟踪容器（含预跑）按 owner 标签复查为零，原数据及失败现场保留。

仓库根目录复核：

```powershell
python -B tools/formal-source-junit/verify_tcc_report_faults_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-report-faults/audit-20261201 --controls
```

本轮未重跑完整 Rust 工作区、AT/XA 真实事务或 Windows 动态故障运行。当前运行限定 Linux 明文/root 数据库；原 TC 明确拒绝报告、TCC 最小授权、TLS、长期负载、数据库故障总门禁及完整 WP05/WP07/Phase4、Phase5–7 继续开放，全计划未完成。
