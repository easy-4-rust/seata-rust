# 正常 MySQL RM 宿主的显式日志轮转

该配置是[既有单文件日志](../phase-1/mysql-rm-host-logging-contract.md)之外的显式模式，按[轮转契约](../phase-1/mysql-rm-host-log-rotation-contract.md)执行。原来不创建输出目录的说明适用于单文件模式；启用本模式后仅创建声明的新日志目录，不创建日志父目录或分支 journal 的目录。

```json
{
  "structured_logs": {
    "path": "/var/log/seata-rust/rm-generation-20261130-01",
    "capacity": 256,
    "maximum_record_bytes": 8192,
    "maximum_file_bytes": 8388608,
    "records_per_sync": 16,
    "sync_interval_ms": 100,
    "shutdown_timeout_ms": 5000,
    "rotation_files": 8
  }
}
```

这是宿主 JSON 的字段片段，其余数据库、journal、探针和 TC 配置照常提供。预先以部署账号建立可信的父目录。`path` 必须是绝对的新目录；已有目录、文件和符号链接均拒绝，不会接管或清理旧现场。Unix 新目录 0700，新段 0600；Windows ACL 仍由部署者配置。重启使用新的明确目录，旧目录按部署留存策略处理。

`rotation_files` 是包含当前段的保留文件数，范围 2–64。上例保留最多八个 8 MiB 段，切换时最多暂时出现一个额外空段；含临时段的配置总预算不得超过 1 GiB。文件以单调编号命名，例如 `segment-00000000000000000001.jsonl`。

```mermaid
flowchart LR
    A[下一条完整原记录] --> B{当前段是否放得下?}
    B -->|是| C[写入并 flush 原字节]
    B -->|否| D[同步旧段]
    D --> E[独占创建下一段]
    E --> F[删除本次目录中超额旧段]
    F --> C
    D -->|失败| G[停止日志任务并触发宿主清理]
    E -->|失败| G
    F -->|失败| G
```

事件不跨段拆分，编号不回绕，不截断或覆盖已有文件。单条记录大于单段上限时返回 ByteLimit，先同步原完整前缀，不为它创建新段或删除旧段。创建失败保留旧段；留存失败停止任务，不能当作正常轮转继续运行。父目录和同 UID 属于部署信任域，不能把目录写权限授予不受信任进程。

`stopped.structured_logs` 的 written_records、written_bytes、synchronized_records 是进程内输出任务的累计事实，包括按留存策略删除的旧段。它们不等于当前目录内容数量，也不证明采集端已接收。SIGTERM 仍先关闭业务资源，再排空并同步日志；SIGKILL 不证明最后一段同步。

库调用使用 `StructuredLogFileSink::start_rotating(receiver, directory, file_config, rotation_config)`；`StructuredLogRotationConfig::new` 及 `validate_file_budget` 不进行写入。原 `StructuredLogFileSink::start` 继续只使用调用方传入的空文件，不自动轮转。文件阶段枚举新增 RotationOpen 与 Retention，使用穷尽匹配的调用方需处理这两个阶段。

固定双 Rust、Linux 原 TC/rbatis、TLS/最小权限及 Undo 改写恢复的[实际证据](evidence/linux-host-log-rotation/README.md)核对了完整原段、最终保留数量和累计同步。验收观察器是只读测试工具，不是远程采集服务。跨重启目录总量、采集确认、系统磁盘配额、告警、systemd 和完整生产门禁仍需部署验收。
