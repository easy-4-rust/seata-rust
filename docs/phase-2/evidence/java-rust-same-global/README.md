# 原 Java 与正式 Rust 参与同一全局事务

事实源：[同全局事务契约](../../java-rust-same-global-contract.md)与[原 V1 DoD](../../../architecture/SEATA_RUST_ARCHITECTURE_PLAN.md#十一v1-definition-of-done)。这项验证复用已有正式 API，不把不同 XID 的锁竞争当成两个服务的同全局事务。

最终现场：[20261130_013802_96bd28e5](20261130_013802_96bd28e5/result.json)，[回归结果](20261130_013802_96bd28e5/regression/result.json)。固定原 Java TC、Java RM/DataSourceProxy/Connector/J 8.0.27、MySQL 8.4.13 与 Rust 1.99.0/1.85.0，共 **12 笔全局事务、20 个真实登记分支**。

| 拓扑 | 决定/故障 | 结束前 Rust schema / Java schema 的值 | 最终值 | 分支数 |
|---|---|---|---|---|
| 同资源同一行 | commit | 31 / 100 | 31 / 100 | 2 |
| 同资源同一行 | rollback | 31 / 100 | 10 / 100 | 2 |
| 同资源同一行 | Java 第二条 SQL 实际 1062 | 11 / 100 | 10 / 100 | 1 |
| 不同 schema/资源 | commit | 11 / 120 | 11 / 120 | 2 |
| 不同 schema/资源 | rollback | 11 / 120 | 10 / 100 | 2 |
| 不同 schema/资源 | Java 第二条 SQL 实际 1062 | 11 / 100 | 10 / 100 | 1 |

每行在两个 Rust 工具链上实际运行。两种 schema 位于同一个独占 MySQL 实例，不能据此称为两个独立数据库服务器；`shared` 仅表示同资源拓扑，不是延期共享锁问题的验收。

Rust Launcher 只发一次原 Begin，把原成功 XID 传给 Java；Java 原 `RootContext.bind` 参与该 XID，不初始化 Java TM，也不发送 GlobalBegin/Commit/Rollback。Rust 通过真实 rbatis Executor 修改并原子提交业务、Java 格式 Undo、SHA 和见证，Java 通过原 ConnectionProxy 执行其业务和 Undo。

```mermaid
sequenceDiagram
    participant R as Rust TM/RM + rbatis
    participant TC as 原 Java TC
    participant J as 原 Java RM/DataSourceProxy
    R->>TC: 一次 Begin
    TC-->>R: 原 XID
    R->>TC: 原 XID 的 Rust 分支登记/报告
    R->>J: 独占夹具传递原 XID
    J->>TC: 同 XID 的 Java 分支登记/报告
    R->>TC: 一次原全局结束
    alt 回滚同一行
        TC->>J: 后登记分支补偿 31→11
        TC->>R: 原 Rust 分支补偿 11→10
    else 提交
        TC->>R: 清理 Rust Undo
        TC->>J: 清理 Java Undo
    end
```

独立审核核对：原 Begin 成功回执、同 XID 的真实 BranchId、原 TC 分支/锁行、双方报告及成功应答、原 Undo 字节与镜像、Rust 持久 SHA/见证/终态、原 Java parser 重读、数据库最终值及 Normal Undo/TC 状态清空。原包与 Windows 内核 TCP PID 绑定两个真实进程；同一行回滚按**首次成功**应答核对 Java 在 Rust 之前完成，不让后续幂等重复回调掩盖顺序。

原 Java `ConnectionProxy#report` 不设置 `resourceId`，真实成功报告中该字段为空；Java 的资源身份通过原登记回执与 TC 行关联。审核保留此语义，没有改写原 Java 报告。提交成功码直接取固定 Java `BranchStatus` 源码的 `PhaseTwo_Committed=5`，不使用手写猜测值。Java 直接使用 MysqlDataSource，其真实加载来源与原 RM/Core、准入 shim 和新编译驱动类逐一核验。

八项**离线证据反例**在独立 D 盘副本中重新计算 catalog（回调分支反例还重算原帧 hash）：不同 XID、错误 TCP 进程、错误 TC 归属、错误 Java 镜像、错误 Rust 摘要、错误回调分支、Java 获得 Launcher 角色及错误首次补偿顺序均被拒绝。它们不是额外的原生事务或生产源码反例。

本次只新增契约、集成驱动与测试，生产 Rust 源码不变。两个版本均完成目标 strict Clippy 和默认功能边界编译；没有重复整套工作区测试或宣称新的总数，继承基线提交 `39346cc28` 的既有回归。全部运行源码/依赖/编译类/二进制摘要、原帧和原始 SQL 结果均已封存。预备现场和审核假设修正前的记录保留，仅本页最终现场作为当前验收；`--historical` 只审核冻结历史源码，不能充当当前源码门禁。

本夹具通过文件传递 XID，不冒充生产 HTTP/RPC 上下文。公开有变化 COMMIT 仍默认关闭；真实业务服务接入、全部写入器、其他驱动/配置、生产权限/证书、并发与崩溃矩阵、完整 WP05/WP07 和 Phase 5–7 继续开放。
