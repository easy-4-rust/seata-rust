# 原版 TC 2.5.0 GNU XA 正常宿主恢复

延续 `tc-250-xa-recovery-contract.md` 的原生 Prepared 身份、唯一 End、三代正常宿主和原控制记录语义，补齐 Rust 1.99.0 / 1.85.0 × commit / rollback 四组 GNU 现场。本契约是既有 Phase 4 的平台增量，不改变公开接口或验收非目标。

```mermaid
flowchart LR
    A["原生产者注册<br/>原生 XA Prepare / 关闭 RM"] --> B["独立核对完整原生 XID<br/>同库业务不可见"]
    B --> C["宿主 1 / 唯一 End<br/>Pending + 真实控制行等待"]
    C --> D["实际 SIGKILL 137<br/>Prepared 与业务保持"]
    D --> E["宿主 2 正式重开 Pending<br/>原 TC 重试 / 原生终结"]
    E --> F["同第二进程干净退出<br/>宿主 3 重开 Completed / 原字节保持"]
```

必须保留：原版 2.5.0 发布物、原 schema、旧 Java 入口和只读类路径；实际 GNU ELF 与编译器/功能图；原 TC 的注册/报告/回调完整字节；真正的 MySQL Prepared format、gtrid/bqual 长度及字节；performance_schema 控制行等待、SIGKILL 137 与非 OOM、旧 SQL 会话退役；三代宿主的容器 ID、内核 PID、启动时间、实际 wait/logs/认证探测；CRC 有效的 Pending → Completed 原日志、第三宿主只读重开、控制/准备证据/提交见证/guard/业务与 TC 物理终态；原生 XA 方向及命令次数。

全部 actor 使用已固定 Ubuntu 镜像、同一 MySQL 网络空间、非 root、只读根、cap-drop ALL、no-new-privileges、有界 PID/内存；二进制及正常宿主配置只读，输出和日志仅挂载 D 盘自有目录。不得用 Windows socket PID 映射冒充 GNU 归属。宿主仅启用 xa；不重发业务 Begin/Register/End，不由生产者代替正常宿主结束分支。

原 End 的已知成功、明确拒绝、未知结果及真实迟到失败分别保留。缺少活跃记录或 Finished 不能单独作为成功依据。四组实际运行、独立语义审计、完整重算目录摘要的反例与复验、双 GNU 目标严格检查和资源清理通过前，不宣称本项完成。

本项仍采用 root 明文测试数据库，不证明 TLS / mTLS、受限账户和凭据轮换组合，也不关闭完整版本矩阵、生产门禁、WP05/WP07/Phase4、Phase5–7 或全计划。
