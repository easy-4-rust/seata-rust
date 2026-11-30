# 正常 TCC 宿主动态上下文更新验证

本增量对应 [宿主合同](../../mysql-rm-host-tcc-contract.md) 的“宿主动态上下文更新验收”。使用 Rust 1.99 与 1.85、原 Linux Java TC、MySQL 及 GNU 正常宿主进程，分别执行提交/回滚与正常/崩溃恢复组合。

| 模式 | 证据 | 全局事务 | 分支 | Registered 报告 | SIGKILL 接管 |
|---|---|---:|---:|---:|---:|
| delayed | [运行记录](20261130_234010_135572b2/result.json) | 8 | 16 | 8 | 4 |
| immediate | [运行记录](20261130_234057_d21e3567/result.json) | 8 | 16 | 16 | 4 |

共 16 笔事务、32 分支、24 次报告、8 次真实锁等待中的强杀接管、64 次 readiness 观察、20 项 GNU 组件验证、124 个只读探测会话和 40 条上下文版本记录。每笔包含静态与动态业务动作，Try 均使用原始 amount=7；动态动作报告更新为 9，提交后业务值分别为 14/18，回滚后为空。Confirm 与 Cancel 都校验最新上下文，拒绝旧值或精度丢失。

原始 receipt、Fence 身份和分支日志保持原始 application_data；上下文表保存连续版本 0..N，各版本摘要独立核验。delayed 报告一次，immediate 报告两次且最后版本包含 final=9。TC 回调携带最后报告值，恢复复用原分支，未重放 Begin/Try/End 或报告。接管通过真实 MySQL 行锁等待、Pending 日志、SIGKILL 137、不同内核 PID 和同日志新进程核对。

Java ActionContextUtil 的标量直接保留；数组与对象使用 JSON 字符串表示。标量及对象字符串内的高精度数字均按原字节/Decimal 核验，不经 f64。固定 Java 源码及来源见 [归档](audit-20261130/java-util-source.json)。

每种模式执行八项重算摘要的语义反例：缺失报告、错误报告状态、缺失响应、回调使用原上下文、重写日志为新上下文且 CRC 有效、数字精度丢失、缺失最后版本、最终业务值错误。16 项全部按预期拒绝，保留现场供独立复核。

早期 [1.99 RED](20261130_233227_df0604a5/result.json) 与 [1.85 RED](20261130_233318_836c95c0/result.json) 证明旧测试业务没有执行所要求的报告，属于夹具缺口。随后 [诊断运行](20261130_233622_10c53b89/qualification.json) 暴露夹具误把 Java 复合值当作原生 JSON 的假设，修正测试与验证器后重跑通过。这些失败不计入合格事务，也不宣称生产实现存在对应缺陷。

897 个生产 Rust/Cargo 文件与 b07323bf25f4bfa12fc2ebfc028d8d00a37cc8b0 字节相同，未修改依赖或公开接口。Windows 两版目标包各 22 passed / 0 failed / 5 ignored，Windows 与 GNU 相关严格 Clippy 均通过，日志见 [检查清单](audit-20261130/checks.json)。完整工作区和 AT/XA 运行本轮未重跑。

复核命令（仓库根目录）：

```powershell
python -B tools/formal-source-junit/verify_tcc_dynamic_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-dynamic/audit-20261130 --controls
```

本轮范围为 Linux 明文、root 数据库运行；不证明 Windows 动态运行、报告丢失/未知结果、最小授权、TLS 或长期负载。原 TC 数据库故障总门禁、完整 WP05/WP07/Phase4 与 Phase5–7 保持开放。总计划未完成。
