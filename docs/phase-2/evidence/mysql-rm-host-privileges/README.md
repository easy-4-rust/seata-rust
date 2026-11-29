# 分离 MySQL AT 部署账号与真实撤权恢复

[正式契约](../../../phase-1/mysql-rm-host-privileges-contract.md) · [部署模板](../../../../deploy/mysql/README.md) · [最终通过包](20261129_234816_80160eb1/result.json) · [双版本回归与十二项证据反例](20261129_234816_80160eb1/regression/result.json)。

| 身份 | 实际授权与边界 |
|---|---|
| 部署者 | 预置用户、TLS、原迁移/唯一绑定及过程；不由宿主自动执行 |
| 锁定元数据定义者 | 本 schema TRIGGER、全局 REFERENCES、固定 012 过程 EXECUTE；ACCOUNT LOCK，运行身份不可登录或维护该对象 |
| X509 写入器 | 逐业务表 DML、仅此 schema 临时表、只读绑定、Undo SELECT/INSERT/DELETE、分支指定更新列及阶段一尝试/报告列 |
| 两个 X509 独立宿主 | 逐业务表补偿 DML、只读绑定、Undo SELECT/INSERT/DELETE、分支 INSERT/SELECT 与阶段/终态列；不能改摘要/见证或访问阶段一尝试表 |

这是固定 MySQL 8.4.13/原 Java TC 的分离部署 profile。SHOW GRANTS 的实际集合与独立预期逐项比较；模板按显式表授权，没有 schema 通配 DML、ALL、PROCESS、运行 TRIGGER/REFERENCES、GRANT OPTION、永久 DDL 或账户管理。写入器的 CREATE TEMPORARY TABLES 是既有显式 INSERT 键真实类型赋值的需求，独立宿主未获该权限。额外 `host_tls_observe` EXECUTE 只属于夹具 init_connect 的原 TLS/线程观察，不进入生产授权模板。

先实际证明三个账号 TLS 1.3 登录和绑定读取成功，再执行共 50 项权限拒绝。覆盖建表/改表/删表、账户、GRANT、全局变量、系统账号/原 InnoDB 字典、绑定写入、Undo 改写、分支身份/历史删除、过程维护，以及宿主摘要/见证/尝试表和临时表。必须是实际 1044/1142/1143/1227/1370 权限错误，错误口令或 TLS 失败不能算权限拒绝。定义者账号实际锁定，运行账号实际 REQUIRE X509。

双 Rust 1.99/1.85、提交与补偿共四笔原 TC 全局事务。每轮先由真正受限的 rbatis 写入器执行 INSERT/UPDATE/读取/DELETE，并回滚原作用域：自身可见未提交行，独立连接仍见种子。实际隐藏触发器和跨库带 CASCADE 的入向外键都被正式准入拒绝，副作用与子表行保持。rbatis 显示继续脱敏；另用同身份核心事务的类型错误确认具体拒绝原因，未放开生产错误回显。

随后原业务 UPDATE 10→11 与 Java Undo/SHA/见证同事务提交。首宿主真实持久 Pending 后死亡；次宿主拒绝仅追加空格的 Undo。恢复原字节前撤销次宿主的 Undo DELETE，原 TC 重试产生可关联实际线程和账号的 MySQL 1142/42000。独立 SQL 确认原 Undo、摘要、阶段一见证、业务 11 和未完成终态保持；补偿方向不会把先执行的业务回滚半提交。恢复同一 DELETE 后，原 TC 在同一个次宿主 PID、XID/BranchId 上完成，提交保留 11、补偿恢复 10，日志重开 Completed/Pending=0。

```mermaid
sequenceDiagram
    participant A as 部署管理员
    participant TC as 原 Java TC
    participant RM as 次宿主（同 PID）
    participant DB as MySQL 原控制事务
    Note over RM,DB: Pending 保留，改写 Undo 已被拒绝
    A->>DB: REVOKE DELETE ON undo_log
    A->>DB: 恢复已核验的原 Undo 字节
    TC->>RM: 重试原 XID / BranchId
    RM->>DB: 补偿或清理、Undo 删除、终态（原子作用域）
    DB-->>RM: 1142 权限拒绝，整体回滚
    RM-->>TC: 原 Retryable 响应
    Note over RM,DB: 业务、Undo/SHA 与未完成状态保持
    A->>DB: 恢复同一 DELETE
    TC->>RM: 再次回调原分支
    RM->>DB: 原控制事务提交
    RM-->>TC: 原成功响应
```

透明录帧器在每个 SDK 回环连接被接受时通过 Windows GetExtendedTcpTable 取得唯一 Established 连接的实际 OwningPid，只保存本夹具端口。原生产者、首宿主和次宿主各自以真实进程清单对应；每代 RM 登记均由原 TC 识别，每个回调响应按原连接/请求 ID 配对。正常网络重连可以产生更多代际，但不能被猜成新进程或跳过拥有者验证。该现场不冒充 Linux 运行证据。

四份 Undo 均由原 Java Jackson parser 实际读取并核验身份/字段；原 TC JAR/pin 保持不变，独立 SQL 与原帧共同核验。双版本工作区各 912 passed / 428 ignored；忽略项不是通过数，本包扩充既有真实宿主忽略测试并实际执行四轮。client、正常宿主、TLS 材料和明文生产者严格 Clippy、正常宿主功能树、格式检查通过，默认业务 COMMIT 门禁保留。

十二项离线证据反例在 D 盘副本修改实际权限、永久 CREATE 成功、元数据登录锁、回调 PID/账号/半补偿、恢复授权、隐藏约束/未提交可见性、TCP 所属 PID及公开测试密钥原字节，并重新计算整个 catalog。独立 verifier 必须按目标原因拒绝，不能仅依赖摘要不匹配。它们是证据强度检查；真实坏授权由初始 RED 的旧宽账号永久建表成功另外证明。

保留的失败包包含：旧宽权限真实 RED、Docker stdin 未传入导致 1305 的夹具错误、误期待 rbatis 原因明文的测试错误、固定三次登记假设，以及完整源码快照中上游公开测试密钥的文件名检查。前者完整源输入按当次冻结摘要逐字核对；其余保留当次 source。早期 native collector 的通过不代替失败的独立审计，不计最终四笔验收。

完整源码快照保留仓库已有的 rbdc `test_server_key.pem` 公开测试夹具，审计仅允许该精确路径与既有 Git 字节 SHA-256 `2dfa4c9fbf07b6db02709ef3318d220912275b230349b045443cd0649daccadf`。新生成的实际运行私钥和 Java truststore 均留在 D 盘；其他 key/p12 路径与修改后的公开夹具都拒绝。

重跑 `native_rm_host_recovery.py --database-tls --least-privilege`；独立核验 `validate_rm_host_privileges.py --evidence <通过包>`；回归 `rm_host_recovery_regression.py --evidence <通过包>`。历史包按其 source 或对应提交源码解释。所有自有 MySQL/TC/宿主进程均已停止，数据及原始失败证据保留。

运行账号可直接执行获授权的业务 DML，所以凭据、业务入口和宿主进程仍是部署信任域；本项不能强制所有外部写入器经过 TC。readiness 的数据库绑定检查在该次业务撤权时仍为 200，不能用作业务权限健康证明。权限健康、完整写入器封闭、证书生命周期/Linux/持续负载、完整 WP05/WP07 与 Phase 5–7 继续开放。
