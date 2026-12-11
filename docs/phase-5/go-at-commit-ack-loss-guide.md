# Go AT 本地 COMMIT 成功但确认丢失

本增量遵循[既有契约](go-at-commit-ack-loss-contract.md)。独立 GNU TC、MySQL 及单个 Windows Go SDK 全程运行，代理转发原本地 COMMIT，捕获 MySQL 实际返回的 OK，独立数据库快照确认业务与 Undo 已提交后才关闭 SDK 连接。没有 SQL 重放、响应改写或进程重启。

| GNU TC | SDK | OK 丢失时 | 原 TM 回滚后 | 结论 |
|---|---|---|---|---|
| Rust 1.99 | 0007+0008 | 193 / Undo 1 | 193 / Undo 1 | 原失败上报导致漏补偿 |
| Rust 1.85 | 0007+0008 | 193 / Undo 1 | 193 / Undo 1 | 同上 |
| Rust 1.99 | 0007+0008+0009 | 193 / Undo 1 | 200 / Undo 0 | 原分支补偿完成 |
| Rust 1.85 | 0007+0008+0009 | 193 / Undo 1 | 200 / Undo 0 | 原分支补偿完成 |

四组 TC 最终均为原状态 11，因此仅凭 TC 终态不能证明业务正确。基线明确属于已复现的不安全行为，不计为功能通过。

## 修复与兼容性

0009 只将 `finishCommitFailure` 的失败报告条件限定为尚未调用本地 COMMIT。COMMIT 已调用而结果未知时保留登记分支、原错误及原连接失效处理，由原 TM 错误路径请求全局回滚。明确的提交前失败仍上报 PhaseOneFailed。TC 对明确失败的既有语义不变。

新增候选修改一个生产 Go 文件及一个原回归文件，原回归保留自动提交 ExecContext、不可重试错误、连接失效和关闭次数检查，只纠正未知提交必须上报失败的旧预期。累计 0007–0009 改动原 845 文件中的四个（三个生产文件、一个测试文件），其余 841 文件、模块依赖、gRPC、Java/Go Undo 格式保持原字节。Rust 生产代码本次未改。该隔离候选尚不代表上游已合并。

## 独立验证

- [总审计](evidence/go-at-commit-ack-loss-20261211_131845_19be8e2e/audit.json)：四组当前源码现场，候选各 346 个执行输入、基线各 340 个；复用 602 个输入已核验的 GNU TC。
- 最终现场：候选 [1.99](evidence/go-at-commit-ack-loss-20261211_131845_19be8e2e/) / [1.85](evidence/go-at-commit-ack-loss-20261211_131845_f995af19/)，基线 [1.99](evidence/go-at-commit-ack-loss-20261211_131845_02b8bb85/) / [1.85](evidence/go-at-commit-ack-loss-20261211_131845_f3f111da/)。12 个拥有者容器已清理。
- 原 COMMIT 包 `0700000003434f4d4d4954`；原成功 OK 包 `0700000100000002000000`。核验器解码 MySQL greeting 物理连接、原 prepared Undo 五个绑定值及实际执行顺序，确认 OK 被扣留而非提交前断线。
- 四阶段原始 RR 一致性快照与派生表逐字核对，业务 UPDATE 和 Undo INSERT 同一本地提交；候选原 Undo 锁定读取、补偿 UPDATE、Undo DELETE 同一新连接事务提交，原始 Seata 回调及分支身份一致。
- [真实 RED/GREEN](evidence/go-commit-unknown-report-20261211_131309_bdf8d0fa/audit.json)：父版本因错误的 PhaseOneFailed 上报失败，候选通过；两个自有用例和原 AT 失败回归合计 10 个 PASS 条目（含子用例），不是全包测试数。
- 候选各 14 项、基线各 11 项离线复制证据反例均拒绝，覆盖伪造 OK 转发、提交前故障、物理连接错配、Undo 镜像、SQL 重放、补偿缺失和基线冒充候选等，共 50 项。
- [清理回归](evidence/go-at-cleanup-regression-20261211_132444_997119f3/result.json)：执行六个真实 finally AST，模拟源码漂移与代理 stop 异常，确认优先保留原错误并继续清理；不是实时容器故障注入。

最早 TDD 准备因生成器引用不存在的契约路径失败，尚未执行行为测试；目录 `go-commit-unknown-report-20261211_131157_fc3add68` 保留。`131229_8bcedbf4` 为实际 RED，`131309_bdf8d0fa` 为最终 RED/GREEN。初步运行及清理顺序修正前现场也保留，总审计只使用上表四组最终输入。

本次未重跑完整 Rust 工作区；旧 0008 回归证据复用，不冒充新执行。完整 SDK、其他数据库故障、更多 SQL、Phase 6–7 与全计划门禁仍开放。rbatis 业务适配保持，TC 当前 SQLx 选型未做全面对比，此次不迁移。
