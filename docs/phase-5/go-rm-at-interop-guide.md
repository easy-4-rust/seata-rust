# Go AT 真实联试与 Getty 心跳候选

双 Rust 1.99/1.85 已在[独立 0007 候选现场](evidence/go-rust-rm-at-candidate-20261211_111430_e7accbc1/audit.json)完成原 Go 驱动的真实 MySQL AT 提交和回滚。每版两个不同 XID、十次 TM/RM 调用、两个实际二阶段回调；提交 100→93→93，回滚 200→193→200，最终零 Undo、TC 分支及行锁。

**最终候选现场修改了固定 Go SDK 的一个心跳响应处理文件，不能计为“未修改原上游全部通过”。** Rust 生产代码、Cargo、持久格式、原 Go 驱动/Undo/编解码和既有 0001–0006 候选保持不变。

## 原上游实际问题

[未修改上游的自然失败](evidence/go-rust-rm-at-20261211_110302_dba7291c/failure.json)中，原本地事务与 RM 回调已经完成，TC 为 Committed/版本 7，业务为 93、Undo/分支/锁已清理，原 Go 日志也记录了成功 GlobalCommitResponse，但原 TM 最后仍等待超时。

原 Getty 的业务与心跳使用不同编号生成器。心跳发送没有响应 callback，不创建 future；原 `client_heart_beat_processon.go` 却在 PONG 到达时按同一数字删除共用 future 表项。原帧中，编号 6 的 PONG 是 `1-server-12.bin`，成功提交响应是 `1-server-13.bin`。业务 future 被移除后，成功响应无法唤醒原等待者。

[确定性红绿测试](evidence/go-heartbeat-future-20261211_111316_19cab6b9/audit.json)通过两个仅在测试中编译的自有文件安装真实业务 future，并调用原已注册处理器：同编号 PONG 必须保留业务 future，随后实际业务响应必须唤醒原等待者并清理它。原源实际失败；仅应用 0007 后通过，相关 Getty future/原心跳处理回归通过。运行时 SDK 不包含这些测试接缝。

## 候选范围

[0007-getty-heartbeat-future-ownership.patch](../../compatibility/seata-go/82570d905919c1c66bb025a3a5979f25390de498/0007-getty-heartbeat-future-ownership.patch)仅移除 Getty/Seata 心跳处理器对业务 future 的清理。[清单](../../compatibility/seata-go/82570d905919c1c66bb025a3a5979f25390de498/heartbeat_future_manifest.json)记录原始/补丁摘要、固定提交及目标文件。

候选直接基于固定原 Go 提交 `82570d905919c1c66bb025a3a5979f25390de498`，不要求或自动应用旧六份候选，也未声称验证了七份补丁的组合。gRPC 分支未改，其 future 归属需要单独验收。未调整原 250ms 心跳、未改线缆编号、未靠重复运行筛选成功。

Git 操作使用单次 `-c core.autocrlf=false`，保留原 LF 字节，不改全局配置。845 个原文件中只有清单目标按指定摘要改变，另外 844 个及 go.mod/go.sum 保持原字节；只添加一个自有业务调用入口。

## 原驱动与独立 SQL 观察

```mermaid
sequenceDiagram
    participant G as Go 原 TM / AT 驱动 / RM handler
    participant T as Rust TC（经显式原字节 mTLS 桥接）
    participant M as MySQL
    participant C as 独立验收控制器
    G->>T: 同通道 TM/RM 注册与 Begin
    G->>M: 原本地事务：UPDATE，取得前后镜像
    G->>T: 原分支登记及精确锁键
    T-->>G: 原分支编号
    G->>M: 原 Undo INSERT，与 UPDATE 同事务 COMMIT
    G->>T: 原一阶段报告
    G-->>C: 本地事务完成，暂停全局决议
    C->>M: 独立观察业务/Undo/会话/分支/锁/回执
    C-->>G: 释放全局决议
    G->>T: 原 Commit 或 Rollback
    T->>G: 同一原分支二阶段回调
    G->>M: 原异步 Undo 清理，或反向 UPDATE/删除 Undo/COMMIT
    G-->>T: 原二阶段结果
    C->>M: 核对最终业务值及零残留
```

| Rust | 最终候选现场 | 执行输入 |
|---|---|---|
| 1.99 | [原帧与 SQL](evidence/go-rust-rm-at-candidate-20261211_111430_e7accbc1/wire-sql-verification.json) | 333 |
| 1.85 | [原帧与 SQL](evidence/go-rust-rm-at-candidate-20261211_111430_6782e140/wire-sql-verification.json) | 333 |

独立读取物理表，验证会话/分支摘要、版本 3→7、每版最终十四条操作回执及零残留。MySQL 原查询日志按物理线程和事务边界核对 UPDATE 与 Undo INSERT 位于同一本地事务；两笔本地事务实际复用同一连接，回滚日志含原 RM 的反向 UPDATE。不能只凭宿主 JSON 认定原子性或补偿。

SDK 配置由运行中实际对象另行导出：AT 池最大连接数 1、TM 结束重试次数 1、250ms 心跳及原默认 json Undo。原 `ReportSuccessEnable` 默认 false，但固定源 `tx_at.go` 仍调用 `report(true)`，实际每版两个一阶段报告；配置与行为分别记录，未修正该上游语义。

Go 锁键原字节为 `ORDERS:1;`/`ORDERS:2;`，TC 保留对应大写表键；原 Go Undo 是普通 JSON，context 参数顺序来自 map，可合法变化。核验器保留原 context 字节相等检查，并按键值验证语义，不重写任何原记录。Undo SHA-256 是验收快照摘要，不代表给原 Go 新增持久化完整性保护。

## 验证与剩余范围

双版各六项离线证据副本反例被拒绝：错误回调分支、物理摘要、同步伪造 Undo 前镜像及摘要、重复 context 键、Undo 移至不同 MySQL 线程、缺失反向 UPDATE。这些是核验器测试，不计为线上故障注入。

候选最终两套数据库/TC/桥接/SDK 均已清理；本轮九次 AT 运行的 owner 容器也均确认删除。原失败、成功探针和检查器修订现场全部保留。最初数据库名错误、检查器对 context 顺序的过严假设、Git 行尾转换和测试日志清理问题分别属于夹具/工具问题，不能计为产品行为红灯；原 PONG 冲突另有自然现场与确定性红灯。

Rust 生产/依赖未改，因此复用 `ce1c1b049` 的 Windows/Linux、十组 SDK 和工作区实际通过记录；独立审计重新核对其执行来源与当前字节一致，没有重复声称本轮重跑。Go 补丁另有原红灯、候选绿灯、受影响包回归和本节真实 AT 结果。

原 Go 上游仍未修复，0007 仅为独立候选。更多 SQL/资源/端点、真实 Go 故障恢复、gRPC、跨语言资源标识/锁键规范及不同 Undo 格式的交叉读取尚未证明。Java/Rust 原 Java Undo 格式与旧记录实现不变。完整 SDK、Phase 5–7 和全计划继续开放。
