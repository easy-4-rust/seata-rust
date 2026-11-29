# Linux MySQL Undo 摘要与恢复验收

对应 V1 清单 WP05/WP07、既有 Undo SHA-256 契约和 Linux 组件运行增量。本次只扩展测试/运行器，不修改生产事务、Java Undo 格式或默认实验提交门槛。

使用既有 Rust 1.99 GNU 目标和 Zig 生成实际 ELF，在固定 Ubuntu Linux 与运行器自有 MySQL 8.4 实例上执行。数据、原始 schema 和可写运行目录绑定 D 盘；Linux 夹具只接受 `/seata-owned-runtime` 下绝对路径，Windows 保持原 D 盘路径约束。运行器必须核验真实挂载和所有权，不向共享数据库发起 DDL。

正式准备和显式实验提交必须产生同身份业务、原 Jackson Undo、schema_version=4、first_phase_committed=1 与 SHA-256。合法、等长改写镜像后，新的独立恢复进程必须返回 UndoChecksumMismatch；原 RM 的真实 TCP 组件回调必须可重试失败，业务、Undo、摘要和终态保持。恢复原始字节后，另一独立进程观察同一提交尝试为 Applied，原 RM 在相同 XID/branch/resource/application_data 上处理重试并完成补偿；不得重登记、重放业务或重新生成摘要。记录原文/改写字节、子进程身份、实际回包和数据库终态。

原 Undo 存储/恢复夹具继续回归历史 schema 路径。跨进程恢复与原 RM 回调为组件测试，TCP 对端不是原 Java TC；本轮不证明原 Java TC 在 Linux 联合数据库现场、进程强杀后的 RM 宿主重启或 systemd。Rust 1.85 Linux 与完整 WP07/Phase 5–7 继续开放。
