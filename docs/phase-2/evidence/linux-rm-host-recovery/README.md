# Linux 正常 RM 宿主强杀、重启与原 TC 重试

当前工具的最新[普通路径两笔回归](20261130_044253_43dc6685/result.json)已通过[独立核验](20261130_044253_43dc6685/audit/independent-validation.json)，catalog 为 `da80784cdb4733941264378f1f143908322740c86008cd67f4b40e7b12b80f03`；对应增加 Linux mTLS 选项后的工具版本。下列旧包保留各自执行阶段的证据。

当前工具在增加数据库 TLS 选项及固定 D 盘临时目录后，已[重新完成普通路径两笔回归](20261130_042218_d5334265/result.json)并通过[独立核验](20261130_042218_d5334265/audit/independent-validation.json)，catalog 为 `8a43700c6c8b965516862d167ba03bc3fb9946dac236a4a3f580a6cf6c13fb07`。以下记录保留原提交阶段的现场与统计；匹配当前工具源码的复核使用本次回归包。[数据库 TLS 组合](../linux-rm-host-database-tls/README.md)另有独立证据。

对应 [WP07 增量契约](../../linux-rm-host-recovery-contract.md)。本轮仅新增运行器、核验器和证据，未修改生产 Rust、配置接口、依赖锁或默认实验提交门槛。

最终现场：[20261130_040227_2c163021](20261130_040227_2c163021/result.json)。Rust **1.99.0 b940084d7** GNU ELF 的正常功能 RM 宿主、原有 rbatis 生产者、固定原 Java TC 和 MySQL 均实际运行于 Linux 容器。Windows 运行控制器、透明帧记录器及原 Java Undo parser。原 TC JAR SHA-256 为 `aef2e8386c97deb78b45c6ad662ad601447def6f5c23537b7d5b1a314654c5d5`；Linux JVM 实际版本为 Temurin 17.0.21.1。

```mermaid
flowchart LR
  P[Linux rbatis 生产者] --> W[Windows 回环透明记录器]
  H[Linux 正常 RM 宿主<br/>强杀后新进程重启] --> W
  W --> T[Linux 原 Java TC]
  T --> M[Linux MySQL]
  P --> M
  H --> M
  H <--> J[D 盘持久分支日志]
```

## 实际完成

| 原 TC 方向 | 重启宿主的真实失败回包 | 同身份成功回包 | 第一宿主 SIGKILL | 第二宿主 SIGTERM |
|---|---:|---:|---:|---:|
| commit | 9 | 1 | 退出 137，非 OOM | 退出 0，clean stopped |
| rollback | 1 | 1 | 退出 137，非 OOM | 退出 0，clean stopped |

每笔事务使用原 rbatis `Executor` 更新真实业务、正式准备及显式阶段一提交/报告。独立数据库观察确认业务、原 Undo、SHA-256、原 TC 分支和锁。生产者持有原数据库屏障，正常宿主持久写入 Pending 后被控制器强杀；Linux 内核 PID、原连接 FD/TCP 快照、镜像、挂载及实际死亡状态封存。原日志重开仍为 Pending。

第二宿主复用同一正常功能 ELF、配置及日志，内核 PID 与第一宿主不同。原 Undo 追加合法 JSON 空格后，原 TC 实际重试取得可重试失败；业务、持久摘要和终态不推进。恢复原始字节后，同一第二宿主及同一 XID/branch/resource 完成提交或补偿。原 TC 的 Global/Branch/Lock 与 Normal Undo 最终均为空，原日志追加 Completed，生产者重新打开核对成功。

两笔事务的原始帧分别证明 Begin、BranchRegister、成功报告及全局结束请求各一次；三个已识别 RM 注册分别属于生产者、第一宿主及第二宿主。原请求 ID/连接与失败、成功响应配对核验，未重放业务。正常宿主单独构建，实际 Cargo 图中的 `seata-db-mysql` **未启用** `experimental_changed_commit`。

第二宿主随后接收真实 SIGTERM，输出 clean stopped、退出 0；在仍存活的 Linux 网络命名空间中实际探测认证 HTTP 端口已关闭。八个自有容器已清理，D 盘数据保留。原 Java parser 在 Windows 读取并语义重编码两份 Linux 产生的 Undo，独立核验器另比较重编码 JSON 字段。

## 独立核验

[最终核验](20261130_040227_2c163021/audit/independent-validation.json)通过源码输入、ELF、正常功能图、真实 Linux JVM、原 TC/驱动挂载字节、全部原始帧、数据库、日志前缀、进程代际和退出状态检查。六项重算 catalog 的证据反例全部拒绝：伪造死亡退出、复用内核 PID、删去失败回包、重复 Begin、替换日志、声称宿主启用实验提交。

最终 catalog SHA-256：`86bdfcabe5ee0d136c4db81205b49a3bac44461b8e14d988f5d03b6003fc5cfa`。

复现使用已有 GNU 目标、Zig、Ubuntu/MySQL/JRE 镜像及固定本机 Java 依赖；不安装工具或拉取镜像。实际跨编译命令保存在最终包 `audit/linux-build.ps1`，随后运行：

```powershell
python -B tools/formal-source-junit/linux_rm_host_recovery.py --build-json <双构建Cargo输出.jsonl> --build-log <构建.log>
python -B tools/formal-source-junit/validate_linux_rm_host_recovery.py docs/phase-2/evidence/linux-rm-host-recovery/20261130_040227_2c163021
```

[首轮探索](20261130_035806_a01c140b/result.json)尚未独立检查关闭后的监听端口；[第二轮](20261130_035929_0f178c44/result.json)暴露 Docker 转发端口可早于原 TC 就绪接受连接，产生未获识别的注册尝试，不能满足最终三代已识别连接核验。最终运行器等待原 TC 的服务启动日志后再启动生产者，重新执行完整矩阵；前两包仅保留探索历史，不用于最终完成声明。

本轮没有重复执行新的双 Rust 全工作区回归，也不声称 Rust 1.85 Linux 通过。mTLS/数据库 TLS 的 Linux 组合、独立主机/systemd、多发行版、生产长负载、完整 WP05/WP07 及 Phase 5–7 仍开放。
