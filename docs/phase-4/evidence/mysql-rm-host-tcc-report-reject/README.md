# 正常 TCC 宿主：原 TC FailedStore 明确拒绝

对应 [宿主合同](../../mysql-rm-host-tcc-contract.md) 的“原 TC 存储失败的明确拒绝”。Rust 1.99/1.85、原 Linux Java TC、真实 MySQL、正常/强杀接管，分别执行 delayed/immediate 报告。

| 报告策略 | 最终证据 | 全局事务 | 强杀接管 |
|---|---|---:|---:|
| delayed | [20261201_004511_1204f395](20261201_004511_1204f395/result.json) | 4 | 2 |
| immediate | [20261201_004731_2423547b](20261201_004731_2423547b/result.json) | 4 | 2 |

共八笔回滚事务、十六分支、八次 Registered 报告、八份原 TC FailedStore(18) 明确拒绝和四次真实业务锁等待强杀接管。没有报告响应丢弃或 Future 取消；它们与先前未知结果/取消矩阵分开计数。两个批次合计二十次 GNU 组件检查、124 个只读探测会话、32 次 readiness 切换，十二项重算摘要语义反例全部拒绝。

TC 使用独立 tc_report_writer 数据库账号，仅授予五张原服务器表的逐表 CRUD 权限；应用夹具和观察者仍为 root，此处不宣称 TCC 应用最小授权完成。代理在原字节发送首份 Registered 报告前设置有界等待屏障。控制器撤销 TC 账号对 branch_table 的 UPDATE，独立 SQL 探测确认 ERROR 1142，才释放原请求。原 TC 的真实存储更新失败后原样返回 FailedStore(18)，代理不合成、更改或丢弃响应。控制器还观察实际 TC 数据库会话、失败后的原表数据，随后恢复 UPDATE 并用同账号确认相同类型语句恢复执行，再允许原 TM 唯一 Rollback。

Rust 返回 ContextReport/Rpc/DefiniteRejected，明确不是 UnknownOutcome；原成功登记回执保留，未确认的动态 Try 回滚，不盲目重发报告。静态 Try 的 id=1/amount=7 提交后由 Cancel 清理，动态 id=2 不提交。两种报告策略都只产生版本 0/1，immediate 不继续第二次报告或 final 变更。

本地上下文版本 1 保存曾尝试报告的 amount=9、精确数字和 Java util 的复合值 JSON 字符串，原 TC application_data 仍为版本 0/amount=7。Cancel 回调使用 TC 实际原参数；正常宿主按已知原版本完成动态空回滚 Suspended=4，静态分支为 Cancelled=3。原文件日志、回执及 Fence 身份不改写为未获确认的新参数。原 TC 全局/分支/锁记录归零，业务为空，每版上下文 SHA 和原日志独立核对。

强杀发生于静态分支真实 MySQL 行锁等待，先观察 Pending 再 SIGKILL=137；不同内核 PID 的正常宿主复用同一日志和原分支完成。独立核验原登记响应 branch ID、原帧、TC 数据、实际业务 COMMIT/ROLLBACK、原日志字节前缀及失效业务会话消失，防止把丢失响应、尝试报告或未提交 DML 当成成功。

每批六个反例重算外层摘要后，分别将原拒绝伪装成功、明确拒绝伪装未知、重放报告、把未确认新参数放入 TC 回调、空回滚伪装普通取消、未确认 Try 伪装已提交；均按语义拒绝，副本留在 D 盘。

真实 TCP 组件 RED 证明旧透明代理会直接转发请求，GREEN 证明新屏障等待显式释放，并逐字节转发原服务器的成功响应。因此拒绝来自 TC 存储失败，不由代理伪造。五份原 Java 源码资产保持提交 cba73e180fd8896a99df6415b859d275122feaa7 的字节，汇总器对照 Git 原对象检查，并核对 FailedStore 的原始序号 18；这五份资产不代表完整 Java 测试迁移已完成。

首轮已观察到真实拒绝，但运行器的权限探测命令变量覆盖 readiness 函数而退出，见 [未合格现场](20261201_003939_7ce87a02/qualification.json)。修正命名后的 [单版本预跑](20261201_004255_2c50eca4/qualification.json) 正常完成，仅作诊断，不计最终八笔。完整矩阵使用 D 盘运行目录和反例副本；容器终态与 owner 标签检查为零后，逐文件 NTFS 压缩自有数据和不可变产物，保留全部字节。

Windows 目标包两版各 22 passed / 0 failed / 5 ignored，Windows/GNU 相关严格 Clippy 通过。897 个生产 Rust、Cargo 清单及工作区锁文件与 ace6a533fefd3bd149f73e79f5c8f05c8ca85ccf 相同，依赖和公开 API 未改。66 个跟踪容器（含诊断轮次）独立复查为零，原数据及失败现场保留。

仓库根目录复核：

```powershell
python -B tools/formal-source-junit/verify_tcc_report_reject_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-report-reject/audit-20261201 --controls
```

本轮未重跑完整 Rust 工作区、AT/XA 真实事务或 Windows 宿主的真实拒绝运行。此范围限定 Linux 明文、单次 BranchReport 的 MySQL 1142/FailedStore，不能替代完整 TC 数据库故障总门禁、TCC 应用最小授权、TLS 或长期负载。完整 WP05/WP07/Phase4 和 Phase5–7 继续开放，全计划未完成。
