# 正常 RM 进程的显式文件日志接入

后续进展：[正常进程日志任务监督](../linux-host-log-supervision/README.md)已用实际原 TC 补齐双 Rust 运行期容量耗尽后的自动关闭与原 Pending 恢复。下文“实际宿主容量耗尽的进程退出/监督待完成”为本轮历史范围；启动中故障专项、阻塞 I/O、轮转留存和完整生产门禁仍开放。

对应 [宿主文件日志契约](../../../phase-1/mysql-rm-host-logging-contract.md)，复用正式 StructuredLogSubscriber、六指标和 StructuredLogFileSink。新增生产宿主接入，未改协议、Java Undo、数据库迁移和默认实验提交门槛。Cargo.lock 只为宿主增加已存在 tracing 的直接依赖边，没有新增包版本或升级。

## 行为与接入

配置缺省不创建文件、不安装 subscriber、不输出日志指标。可执行入口在连接数据库前显式调用 HostConfig::start_process_logging；库入口 MySqlRmHost::start 不自动安装全局 subscriber。已有全局订阅器不会被替换。

宿主文档的可选配置示例：

```json
{
  "structured_logs": {
    "path": "/journal/rm-generation-two.jsonl",
    "capacity": 256,
    "maximum_record_bytes": 8192,
    "maximum_file_bytes": 8388608,
    "records_per_sync": 16,
    "sync_interval_ms": 100,
    "shutdown_timeout_ms": 5000
  }
}
```

path 必须为绝对路径且父目录已存在。校验不创建文件，打开使用 create_new，既有路径拒绝并保留原字节；Unix 文件模式为 0600。进程重启须显式提供新的日志文件路径，分支日志继续使用原路径。文件不自动轮转、覆盖或追加。

业务关闭后才关闭日志并等待排空、最终 sync_all。启用时，clean stopped JSON 增加 written_records、synchronized_records、written_bytes、sync_operations 的 structured_logs 报告；失败或超时不输出 clean stop。日志错误保留固定阶段，业务与日志同时失败时保留原业务错误并附 structured_logs_cleanup_failed=true。关闭日志时停止 JSON 保留原字段。

## 实际结果

最终 [Rust 1.99](20261130_054930_a3f1a063/result.json) 和 [Rust 1.85](20261130_054940_94ceff47/result.json) 各完成原 Java TC 提交、回滚两笔，共四笔。实际正常宿主同时使用 Linux 非 root/只读配置隔离、X509 数据库分离授权、TC mTLS 和续期证书。原 Pending 强杀、Undo 改写拒绝、原字节恢复后权限 1142/503、重新授权后同 PID/分支成功继续通过。

| 版本 | 提交日志条数 / 字节 | 回滚日志条数 / 字节 | 最终确认 |
|---|---:|---:|---|
| 1.99 | 96 / 36843 | 21 / 8116 | 每条已同步 |
| 1.85 | 97 / 37165 | 26 / 10072 | 每条已同步 |

合计 240 条正式日志，包含真实摘要拒绝、控制失败及成功回调。独立检查每条原 XID/BranchId 和资源 SHA-256、文件 0600/65532 所有者、实际文件原字节/行数与 stopped 同步报告相等；密码、令牌、原 JDBC URL、SQL 和私钥哨兵缺席。六条日志计数在认证指标中实际出现，无丢弃；它们不代替文件同步报告。第一宿主 SIGKILL 文件原字节保留，未声称强杀时最后一条已同步。

另有当前 ELF 的 [未启用日志回归](../linux-rm-host-privileges/20261130_054755_28a66d18/result.json)，实际两笔原 TC 全局事务通过；停止事件无新增字段、指标无六条日志序列。[独立默认核验](audit/default-profile-validation.json)。本轮正式矩阵合计六笔，中间调试/通过现场不重复计数。

Windows 双 Rust 宿主各 **10 passed / 1 ignored**；一个通过的父测试实际启动四个独立子进程，验证真实文件最终同步、容量错误、业务/日志双重错误和 subscriber 冲突。CLI 测试验证预算拒绝不创建文件、原日志不覆盖、数据库启动失败后的日志收尾。Windows 与 GNU Linux 两版全目标严格 Clippy 通过；没有重新宣称全工作区测试。既有 transport 检查仅复用一次执行，shared-windows-checks.json 标明来源。

首个测试在旧实现因 host_document 而非 structured_logging 失败，修复后通过；红色输出在 audit。首个 Linux 调试现场 20261130_054414_b51f25e1 已有真实同步报告，但验收器仍按旧 stopped JSON 比较而失败；记录保留。其后两个中间通过现场尚未把新增未跟踪源码全部纳入 git ls-files，最终两包已在纳入新增源码清单后重新执行；中间包不作为最终源码冻结或计数基线。

## 独立核验与边界

各最终现场 audit/independent-validation.json 检查原 TC/数据库/OS、权限恢复和真实文件；catalog_sha256 指添加最终审计前的输入摘要，封存摘要见 [索引](audit/final-catalogs.json)。[七项证据反例](audit/negative-controls.json)先验证副本通过，再重算 catalog 后分别改变同步条数、字节数、身份、敏感字段、文件权限、摘要事件或日志指标，均被拒绝，包含与保留的真实文件绑定比较。

```powershell
python -B tools/formal-source-junit/validate_linux_rm_host_logging.py docs/phase-2/evidence/linux-rm-host-logging/20261130_054930_a3f1a063
python -B tools/formal-source-junit/validate_linux_rm_host_logging.py docs/phase-2/evidence/linux-rm-host-logging/20261130_054940_94ceff47
python -B tools/formal-source-junit/linux_rm_host_recovery.py --structured-logs --least-privilege --isolated-host --tc-mtls --database-tls --version 1.85 --build-json <三目标构建.jsonl> --build-log <构建.log>
```

所有本次容器已清理，开发、缓存和私钥仅 D/E。尚未完成实际正常宿主容量耗尽的进程退出/监督验收、超时 I/O 的部署演练、轮转保留、远程认证采集、告警、长期负载与完整 WP05–07/Phase 5–7。当前容量失败为独立进程中的 HostLog API 测试，不冒称已运行真实 TC 宿主容量故障。文件 sync_all 不证明断电或目录元数据持久性。
