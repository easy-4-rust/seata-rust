# 显式权限与当前约束驱动的宿主就绪

规格：[权限健康契约](../../../phase-1/mysql-rm-host-access-health-contract.md)；部署：[配置指南](../../mysql-rm-host-access-health-guide.md)。仅声明清单的宿主启用新检查，默认绑定健康语义保留。

最终现场：[20261130_002640_d1ca98ae](20261130_002640_d1ca98ae/result.json)，[回归结果](20261130_002640_d1ca98ae/regression/result.json)。MySQL 8.4.13、固定原 Java TC、X509 分离账号、Rust 1.99.0/1.85.0，四笔原全局事务和原 Java Undo parser 均通过独立审核。

- 每例同一首宿主执行七项变更：Undo DELETE、第二张业务表列 UPDATE、恢复终态列 UPDATE、元数据过程 EXECUTE、第二张表 SELECT、当前触发器、当前入站外键。每项实际 HTTP 503，恢复后同 PID 回到 200，live 保持可用；业务行、自增序列和既有控制记录不变，共 28 项。
- 第二宿主接管 Pending，先拒绝改写 Undo。原字节恢复但 Undo DELETE 撤销时，实际 MySQL 1142、正式回调失败计数继续增长、readiness=503；回调保留 Pending/原 SHA/原 Undo/业务值。授权恢复后，同 PID 回到 200，原 TC 完成同一个分支的提交或补偿。
- Windows 内核 TCP PID 将原登记、重连代际、回调和应答分别绑定到生产者/首宿主/接管宿主；每次原登记均有原 TC 应答，强杀时间边界禁止混用进程代际。
- [核心原 MySQL 报文证据](../mysql-at-access-prepare/README.md)独立证明 DML 只 Prepare、不 Execute，包含五项撤权、64 表及实际锁等待取消/超时。
- [实际源码反例](../mysql-rm-host-access-mutant/20261130_002506_d2c9376e/result.json)在 D 盘保留完整工作区和原锁文件，唯一行为改动将权限检查换成绑定检查。两版本均真正构建并运行宿主，因撤权后未返回 503 被 HTTP 夹具拒绝；没有更改正式源码。此为真实产品反例，另有 12 项重新计算 catalog 的离线证据反例，二者分开记录。
- 两版本全工作区各 **916 passed / 429 ignored**；实际已完成会话日志原样导入回归包，不重复执行。MySQL/client/host/TLS/明文生产者严格检查通过，正常宿主 feature tree 不含业务阶段一提交功能。

```mermaid
flowchart LR
    A[声明业务表清单] --> B[原实例与 JDBC 绑定]
    B --> C[当前元数据和约束]
    C --> D[只准备固定 DML]
    D --> E{全部通过且未过期}
    E -->|是| F[readyz 200]
    E -->|否| G[readyz 503]
    G -->|原权限恢复，同 PID 重采样| B
```

未计入最终通过的尝试亦保留：`cli_red_20261130` 是新字段未实现时的真实 RED；`20261130_002205_346243ac` 的运行通过但旧独立审核不接受首宿主同 PID 重连，已记录拒绝并以新冻结现场重跑。两个 `counterexample.json` 现场是故意失败的产品反例，不能按通过的生产现场统计。

这仍是固定数据库/TC/Windows 现场。部署者负责业务清单完整性；新增表、运行时权限竞态、未纳入 AT 的写入器、长期容量、Linux、完整 SQL/ORM、证书运维和 Phase 5–7 的完整门禁均未关闭。健康探针不会自动授权或建表。
