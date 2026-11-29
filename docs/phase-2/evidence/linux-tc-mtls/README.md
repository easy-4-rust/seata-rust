# Linux TC mTLS、客户端续期与原 Pending 恢复

当前现场更新：[Rust 1.99](20261130_051037_ed0633b2/result.json)、[Rust 1.85](20261130_051037_4026a300/result.json)均使用首次等待前信号修复后的正常宿主，实际 Linux 各两笔提交/回滚。各 10 个认证会话、65 次拒绝、五种 TC 身份拒绝及五种数据库拒绝通过；Undo 改写回调失败分别 5/1、8/1 次，原字节恢复后各同分支成功。各两次 SIGKILL 137、两次 SIGTERM 0，Java parser 各两例。独立核验在各 audit/independent-validation-current.json；其中 catalog_sha256 指添加最终审计文件前的输入目录摘要，最终目录摘要见 host-early-signals/audit/final-catalogs.json。Windows 检查明确共享一次执行记录，不重复计数。

本次唯一生产修复、真实 SIGINT 红绿测试和 Rust 1.85 隔离 GNU 标准库见 [首次等待前信号证据](../host-early-signals/README.md)。下面为上一轮 Rust 1.99 历史现场，不再表示当前仅有单版本证据。侧车仍是验收夹具，完整生产门禁继续开放。

对应 [WP07 增量契约](../../linux-tc-mtls-contract.md)。本轮仅修改测试夹具、运行器和核验器；生产 TM/RM、协议、宿主实现、依赖锁和默认实验提交门槛未改。

最终现场：[20261130_043856_ac7675cd](20261130_043856_ac7675cd/result.json)。Rust 1.99 的正常 RM 宿主、rbatis 生产者、mTLS 测试侧车、固定原 Java TC 及 MySQL 均实际运行于 Linux。Windows 负责控制和原 Java Undo parser。固定原 TC 保留现有协议入口，mTLS 由同网络命名空间内的 Linux 测试侧车终止，后端固定连接 `127.0.0.1:8091`；此模式没有发布 TC 明文宿主端口。

```mermaid
flowchart LR
  P[Linux rbatis 生产者] -->|TLS 1.3 / 客户端证书| S[Linux 测试侧车<br/>校验证书与叶指纹 / 原帧记录]
  H[Linux 正常 RM 宿主<br/>强杀后使用续期证书重启] -->|TLS 1.3 / 客户端证书| S
  S -->|同命名空间回环原字节| T[Linux 原 Java TC]
  T -->|JDBC 身份验证| M[Linux MySQL TLS 1.3]
  P --> M
  H -->|X509 / 身份验证| M
  H <--> J[D 盘原 Pending 日志]
```

## 实际结果

组合矩阵提交/回滚两笔均通过：第一正常宿主使用原客户端证书，写入 Pending 后被真实 SIGKILL；第二宿主使用同根/SAN 下不同密钥的续期证书及原日志。改写 Undo 的原 TC 回调分别失败 6、1 次；恢复原字节后，同一 PID、XID/branch/resource 成功，原日志追加 Completed，原 TC 与 Normal Undo 收敛。两次真实 SIGTERM 退出 0、监听关闭和原 Java Undo parser 语义重编码通过。

Linux 侧车实际记录 **10 个已认证会话、65 次被拒绝连接**。已认证会话全部为 TLS 1.3、cipher 非空；每个原始协议帧均位于该连接认证与关闭之间，两个方向的记录帧字节数与真实转发计数相等，最终活跃处理器为零。原生产者、第一宿主、第二宿主的三个已识别 RM 注册分别使用原证书、原证书、续期证书；生产者的 peer trust binding 与固定根/SAN 材料一致。

五种 TC 身份场景实际被拒绝且未向原 TC 转发数据：错误 SAN、错误根、无关根客户端、同根但未批准的客户端，以及没有客户端证书。后一场景使用真实无客户端身份的 Rust TLS 探针，服务器明确记录 missing_client_cert。同根未批准身份通过证书链验证后，由真实叶指纹准入拒绝。拒绝连接数包含启动重试，不等同于独立场景数。

本轮还启用既有 MySQL TLS 1.3/X509 与五种真实数据库拒绝，并核验宿主实际 cipher、连接释放与私钥仅留 D 盘。同版工具另完成[数据库 TLS 单独组合两笔](../linux-rm-host-database-tls/20261130_044253_13ee1c89/result.json)及[普通路径两笔](../linux-rm-host-recovery/20261130_044253_43dc6685/result.json)。正式矩阵合计六笔原 TC 全局事务，各原 Begin/BranchRegister/成功报告/全局结束请求一次。

Windows Rust 1.99/1.85 各 **9 passed / 5 ignored**，两个受影响测试目标的严格 Clippy 通过；需要控制器的两个新目标已在 Linux 现场显式执行。没有重新宣称双版本全工作区测试数量，也没有宣称 Rust 1.85 Linux 通过。

## 独立核验

[最终核验](20261130_043856_ac7675cd/audit/independent-validation.json)检查真实 Linux 镜像/内核 PID、正常宿主构建图、原 TC/驱动、原始协议帧、数据库、日志前缀、认证先于转发、续期身份及字节计数。七项重算 catalog 的证据反例全部拒绝：关闭客户端认证、续期身份未使用、TLS 降级、空 cipher、认证前转发、拒绝场景出现转发、丢失无证书拒绝原因。

最终 catalog SHA-256：`785dca6cf76d672ab9cae7a05676bbfaef2fdc5aee2753ef79255136428321dd`。

复现沿用已安装 GNU 目标、Zig、固定 Ubuntu/MySQL/JRE 镜像及双构建+侧车的 Cargo 输出。实际命令在 `audit/linux-build.ps1`，Windows 检查在 `audit/windows-checks.ps1`；无工具安装、无镜像拉取，缓存/临时文件/私钥落 D/E：

```powershell
python -B tools/formal-source-junit/linux_rm_host_recovery.py --tc-mtls --database-tls --build-json <三目标构建.jsonl> --build-log <构建.log>
python -B tools/formal-source-junit/validate_linux_tc_mtls.py docs/phase-2/evidence/linux-tc-mtls/20261130_043856_ac7675cd
```

[首轮功能现场](20261130_043618_5b39643f/result.json)保留了 Rust 1.85 严格 Clippy 对十六进制字符串构造的失败；其实际源码按运行时冻结摘要封存。修正夹具的字符串构造后重新构建并执行最终现场与双版本检查，首轮不计最终门禁通过。

侧车属于受控验收夹具，生产发布、容量/防护及运维仍待完成。Rust 1.85 Linux、证书撤销和完整轮换生命周期、Linux 最小权限组合、独立主机/systemd、多发行版、长负载及完整 WP07/Phase 5–7 继续开放。
