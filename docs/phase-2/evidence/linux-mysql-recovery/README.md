# Linux/MySQL：Undo 摘要、独立进程恢复及原分支回调

对应 [WP05/WP07 增量契约](../../linux-mysql-recovery-contract.md)。本轮增加测试和受控运行器，生产 Rust、原 Java Undo、迁移和依赖锁均未修改。

最终现场：[20261130_034232_5fa4956991](20261130_034232_5fa4956991/verified.json)。既有 Windows Rust 1.99.0 GNU 目标和 Zig 0.16.0 跨编译，实际 Linux ELF 在固定 Ubuntu 24.04 中执行；MySQL 8.4.13 镜像 ID 为 `sha256:a81d043930e51745522bd5c430961cf8286f0a23f0a9a2a6e0108f7ea71b0902`。测试与数据库共享自有网络命名空间，无宿主端口；数据和可写运行目录绑定 D 盘。容器已清理，D 盘数据保留。

## 实际执行

| Linux 目标 | 通过 | 忽略/排除 |
|---|---:|---|
| 新摘要/独立进程/同分支回调 | 1 | 子程序目标由父测试另启两个 OS 进程 |
| 原 Undo 存储 | 12 | 0 |
| 原 RM 恢复 | 10 | 1 个 Windows 子程序路径用例明确排除 |
| MySQL 库测试 | 73 | 7 ignored |

合计 **96 passed / 7 ignored**，另明确排除上述 Windows 路径用例，不把它算作通过。双 Windows Rust 1.99/1.85 各 **73 passed / 32 ignored**，三个集成目标严格 Clippy 均通过；Windows 的 ignored 不代表运行了本轮数据库现场，没有重复宣称全工作区通过数量。

新用例从正式准备与显式实验提交入口得到业务、原 Jackson Undo、schema_version=4、first_phase_committed=1 和匹配原始字节的 SHA-256。将 `prepared_fixture` 合法等长改为 `tampered_fixture`，Rust Jackson parser 仍接受文档；新的恢复进程从持久提交尝试取得原身份，实际返回 UndoChecksumMismatch。原 RM 真实 TCP 回调返回 PhaseTwoRollbackFailedRetryable，业务/Undo/摘要保留、terminal=0。

恢复原始 Undo 字节后，另一独立进程观察同一尝试为 Applied；原 RM 在相同 XID/branch/resource/application_data 上重试并返回 PhaseTwoRollbacked。业务恢复为空、Normal Undo 清理，保留同身份 `log_status=1`、正文 `{}` 的防悬挂 Guard；持久终态为 phase=2、terminal=1。两子进程只读取和恢复原尝试，不重新登记或重放业务。

## 证据与复核

- [原字节、改写字节和摘要](20261130_034232_5fa4956991/observations/checksum-observation.json)、[改写恢复进程](20261130_034232_5fa4956991/observations/child-modified.json)、[原字节恢复进程](20261130_034232_5fa4956991/observations/child-restored.json)。
- [实际 Linux 日志](20261130_034232_5fa4956991/live_linux_checksum.log)、构建 JSON/ELF 摘要、Docker PID/镜像/挂载/退出状态、全部源码输入摘要及三个测试源码快照保存在同包。
- [Windows 专用路径的真实 Linux 首次失败](20261130_034232_5fa4956991/windows-only-path-red.log)先于夹具调整。Windows 仍只接受 D 盘绝对路径；Linux 只接受绑定到 D 盘的 `/seata-owned-runtime`。
- [首次新用例运行](20261130_034232_5fa4956991/checksum-first-run.log)因错误期待 Undo 表为空而失败。随后收紧为同身份 Guard 的状态/正文及完整数量断言，未修改生产实现。
- [独立核验](20261130_034232_5fa4956991/audit/independent-validation.json)通过。五项重算 catalog 的证据反例均拒绝：摘要不匹配、改写恢复被改为 Applied、子进程 PID 重用、Guard 改为 Normal、删除 RM 恢复套件。

最终 catalog SHA-256：`4c4945242f804d47b59dff801e554f02a35347990edaed59c0993766bb6b3fb7`。

运行器 `tools/application-signals/linux_mysql.py` 接受现有、带本次所有权标签的 MySQL 状态 JSON 和 Cargo 构建 JSON；运行前核对不可变镜像、实际存活进程、D 盘数据挂载，退出时仅清理自有容器。封存的 `audit/owned-mysql-setup.py`、`linux-build.ps1` 与 `windows-regression.ps1` 保留本机实际准备/构建命令。重建时先运行准备脚本，在状态 JSON 中设置新的 E 盘 evidence 目录，并使用新构建 JSON；不要复用已清理容器的旧状态。

```powershell
python -B tools/application-signals/linux_mysql.py --state <新自有状态.json> --build-json <新Cargo构建.jsonl> --build-log <新构建.log>
python -B tools/application-signals/verify_linux_mysql.py docs/phase-2/evidence/linux-mysql-recovery/20261130_034232_5fa4956991
```

边界：TCP 对端是组件夹具，不是原 Java TC；本轮没有执行原 Java parser，也没有强杀原 RM 宿主再重启。历史 schema 仍由原 Undo/RM 目标回归，生产兼容路径未改。本轮尚不覆盖 Rust 1.85 Linux、原 Java TC 的 Linux 联合数据库现场、systemd/独立 Linux 主机、多发行版或生产长负载，完整 WP05/WP07 与 Phase 5–7 继续开放。
