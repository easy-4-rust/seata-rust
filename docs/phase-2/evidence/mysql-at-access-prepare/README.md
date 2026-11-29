# RM 权限采样的真实 MySQL 报文验证

契约：[显式权限健康](../../../phase-1/mysql-rm-host-access-health-contract.md)。本页只证明核心采样的固定现场，不代表整个宿主或生产部署验收完成。

现场：[20261130_001914_546e0c5d](20261130_001914_546e0c5d/result.json)，MySQL 8.4.13，Rust 1.99.0 / 1.85.0。两个实际测试进程均通过，独立报文审核输出 `AT_ACCESS_PREPARE_VERIFIED 9e6903e9efd0718388fd618435572f333db9b5a808e1f8da1d42b3709bb20075`。生成的原始包、执行二进制摘要、冻结源码、命令结果和独立 SQL 观察均保留。

- 每个版本撤销并恢复 Undo DELETE、业务 INSERT、非主键列 UPDATE、第二张表 SELECT、恢复表终态列 UPDATE；实际错误为 1142/1143，恢复后新采样成功。
- 64 张仅主键业务表全部经过原 MySQL prepare；只有主键的表不要求 UPDATE。
- 原包按物理连接和原 statement ID 匹配 Prepare 与 Execute，拒绝任何业务/控制 DML Execute 或文本 DML。元数据查询实际执行。
- 实际持有表锁、观察服务端 PENDING MDL，再取消采样或触发 300ms 操作期限；等待消失，后续新采样成功。
- 业务行始终为 `(1,10)`，AUTO_INCREMENT 仍为 1000，TC/Undo/恢复/尝试表均为零。

```mermaid
sequenceDiagram
    participant P as 权限采样
    participant R as 原包记录器
    participant M as MySQL 8.4.13
    P->>R: COM_STMT_PREPARE 固定 DML
    R->>M: 原字节转发
    M-->>P: 原 statement ID 或 1142/1143
    Note over P,M: 准备好的 DML 不执行
    P->>M: ROLLBACK 并关闭独占租约
```

首次现场 [20261130_001449_381f693e](20261130_001449_381f693e/result.json) 失败并保留：夹具错误地通过预处理协议调用 `LOCK TABLES`，MySQL 返回 1295。随后仅将夹具 LOCK/UNLOCK 改为文本协议，重新冻结源码、构建并完成双版本现场。未把失败包改为通过。

该现场使用显式回环明文，以检查原始 MySQL 包；其观测账号具有额外元数据权限，不能作为生产最小权限/X509 账号验证。正常宿主 HTTP、原 TC 重试和真实移除门禁的反例须另外验收。未声明的业务表、运行时权限竞态、Linux 和生产容量仍开放。
