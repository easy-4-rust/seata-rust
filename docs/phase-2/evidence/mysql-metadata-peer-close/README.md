# 自有 MySQL 会话关闭与持续负载验收

本次对应[元数据关闭契约](../../mysql-metadata-peer-close-contract.md)及[自有池关闭契约](../../mysql-owned-pool-peer-close-contract.md)。旧版在原 COM_QUIT 仍被代理扣留、服务端会话仍存在时就返回关闭成功；真实客户端连接随后进入 TIME_WAIT。只调整元数据辅助连接仍不足以完成持续负载：业务和控制事务原有 `close_on_drop` 也持续关闭物理会话。

## 实现与兼容性

维护的 SQLx MySQL 驱动新增显式 `close_with_peer_eof`：排空原结果、发送原 COM_QUIT，然后等待零个应用字节的 EOF。额外字节、其他网络错误和取消均不记为关闭成功。沿用调用方的绝对期限，不重发业务 SQL、不重新连接，不把连接关闭当作 COMMIT 成功证明。

三个元数据辅助连接显式调用该方法。Seata 池仅在成功完成原会话初始化及身份检查后启用 `enable_peer_eof_close`；普通 `Connection::close` 只有在无活动事务、无待处理结果、无待写字节时采用新策略。默认未启用的驱动连接、活动事务、提交结果未知以及 `close_hard` 保留原路径。原 `close_on_drop`、元数据新会话、MDL、当前表约束、UUID/schema 身份检查和权限边界保留。

`third_party/sqlx_mysql/peer-close.patch` 可从提交 `1dffb0978c6a7356002bc5f9059ccd5edca0b2d3` 的两个连接文件精确重建新字节。上游清单现在明确五个修改文件；认证实现、认证配置版本及 Cargo.lock 原字节保持。完整源输入归档包含 crates 与第三方维护副本。

```mermaid
flowchart TD
    A[原物理连接关闭] --> B{Seata 已启用且协议空闲?}
    B -->|否| C[沿用原关闭和清理路径]
    B -->|是| D[发送原 COM_QUIT]
    D --> E{读取对端流}
    E -->|零字节 EOF| F[释放原连接并完成关闭]
    E -->|额外字节或其他错误| G[返回错误并释放资源]
    E -->|期限或取消| H[保持取消语义 不报告关闭成功]
```

TLS 用例使用真实 Required TLS 并记录 cipher。这里证明的是 TLS 应用流 EOF 与选定客户端四元组的观察结果，不声称所有 TLS 后端均完成双向 close_notify，也不把它等同于独立抓包证明原始 TCP FIN。此组件夹具不承担 CA 身份验证；Linux 组合回归另覆盖 X509 和错误身份拒绝。

## 实际验证范围

| 验证 | 实际结果 | 证据 |
|---|---|---|
| Windows Rust 1.99 / 1.85 组件 | 每版八种真实 MySQL 场景，共 16 项通过 | [逐例审计](audit/component-validation.json) |
| QUIT 扣留 | 原服务端会话仍存在时关闭等待；释放原 QUIT 后同一 Future 完成 | 各版 `pass` 与 `pool` 包 |
| 默认兼容、活动事务 | 未启用连接仍提前关闭；启用但活动事务沿用原路径；显式活动关闭拒绝，业务回滚 | 各版 `default`、`pool-active`、`active` 包 |
| 异常及 TLS | 多余字节拒绝；期限取消不算成功；真实 TLS 空闲关闭通过 | 各版 `extra`、`deadline`、`tls` 包 |
| 组件证据反例 | 重算摘要后八种削弱全部拒绝 | [反例结果](audit/negative-controls.json) |
| 受影响库与严格检查 | 每版 73 passed / 7 ignored；两个目标严格 Clippy 通过 | `audit/1.*` 原输出及执行脚本 |
| 外部依赖配置 | 十二个配置，四个正确配置接受、八个漏配/错误版本配置拒绝 | [当前矩阵审计](audit/external-profile-matrix.json) |
| COMMIT ACK 丢失 | 双版有变更/无变更四例仍为 Unknown；原业务 COMMIT 不重放，旧会话清理、池槽位恢复 | [原连接审计](audit/unknown-pool-regression.json) |
| 默认原 TC 并发矩阵 | 双版 208 笔及 120 项证据削弱通过 | [默认矩阵](../at-concurrent-load/java_20261130_083434_b17a2258/audit/independent-validation.json) |
| 持续原 TC 负载 | 每版同进程 256 轮、8 并发、2048 笔；合计 4096 笔通过 | [持续审计](audit/sustained-validation.json) |
| 持续证据反例 | 重算摘要后八项资源、PID、时钟、进度、产物及退出状态削弱全部拒绝 | [反例审计](audit/sustained-negative-controls.json) |
| Linux 组合回归 | 双版四笔原 TC 事务；rbatis、TLS/X509、隔离、最小权限、强杀、Undo 改写拒绝/还原后同分支完成 | [Linux 审计](audit/linux-regression.json) |

Linux 最终包为 `../linux-rm-host-logging/20261130_085811_5123a73a` 与 `40ade4ea`。两版 Windows 正常宿主另各 10 passed / 2 ignored，双平台宿主严格 Clippy 通过；当前拆分测试数量与历史整合测试包分别识别并如实记录。第一次 Linux 组合运行 `085306_27bf0f70` / `faa6bebe` 的运行断言通过，但旧源清单遗漏三个未提交测试/补丁文件，故不计为完整审计通过；修正控制器纳入未提交输入后重跑。缺少附加 Windows 日志时的初次独立审计错误输出也保留，最终包附实际重新执行的日志。

Rust 1.99 实际事务活动 827.360225 秒，Rust 1.85 为 831.710680 秒；最大轮间隔分别 183/319 微秒。每版 147 次原进程资源采样。审计绑定每笔 XID/branch、原 TC 帧、数据库与 Undo/SHA、journal、编译命令、PE 摘要及完整产品/依赖输入，未降低 256 轮或至少 300 秒的门槛。

额外 Windows 网络观察在运行中途才启动：1.99 观察 119 次、599.079 秒；1.85 观察 120 次、604.127 秒。窗口内目标数据库端点的客户端 TIME_WAIT 均为零，记录包含原进程句柄存活、PID、原创建信息、容器身份和端口。不能把此窗口表述为全程网络采样。`GetExtendedTcpTable` 只按目标 PID/端口/四元组过滤；实际 loopback 单测核对结构、字节序、Established 和 TIME_WAIT。接口定义见 [Microsoft 文档](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable)。

四项 ACK 丢失包沿用已有验收器的运行断言；新增审计独立核对原连接帧、旧服务端会话、Unknown、替代会话和最终状态。它们不追认成具备新组件包完整源快照的运行。外部依赖矩阵也明确只复核本次编译、来源和诊断，不冒称重跑历史全工作区及旧红色对照。

## 保留失败与边界

- `20261130_075917_ac7cbe11` 是旧版真实提前关闭红色对照；旧编译产物后来被重建，不将现有 PE 追认为旧产物。
- `20261130_080121_33cc432b` 是未排空 fetch-one 尾部结果的失败原型；后续才加入排空。
- 仅修改辅助连接的 `../at-concurrent-load/java_20261130_081215_41fc74c5` 仍出现实际 10048；同批 1.85 的 `26d14744` 为显式中断以修正夹具，不能标作产品失败或通过。
- 早期活动事务夹具误用预处理 START TRANSACTION，MySQL 返回 1295；最终夹具使用原生 raw SQL。早期 PowerShell 网络查询超时、UTF-8 读取错误等包保留，均不计入最终 16 项。
- 最终组件包由 `audit/component-validation.json` 精确列出，其余现场仅为历史原型。上次已提交的持续失败保留在[调查记录](../at-concurrent-load/SUSTAINED_INVESTIGATION.md)，其 1.99 Unknown 与 1.85 10048 不能混同。

rbatis 已通过 `seata-orm-rbatis` 接入：真实 Executor 持有原 `MySqlLocalTransaction`。业务、Java Undo 和 SHA-256 保持同连接同事务；这次修复发生在它们共有的底层连接生命周期。

这是选定平台、驱动、数据库和原 Java TC 的有界资格验证，不是容量上限或生产 SLA。长期压力、独立主机/systemd、日志轮转和采集、完整写入器准入、完整 WP05–07 与 Phase 5–7 仍开放。全计划未完成。
