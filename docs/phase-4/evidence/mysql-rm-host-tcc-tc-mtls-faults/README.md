# TCC TC mTLS 与报告故障联合验收

对应[验收合同](../../mysql-rm-host-tcc-tc-mtls-faults-contract.md)。[统一独立复核](audit-20261201/validation.json)已实际执行 --controls，六组均通过。完整宿主、安全、生产及全部计划门禁仍开放。

```mermaid
sequenceDiagram
    participant RM as 阶段一 RM/TM · A
    participant S as 测试 TLS 侧车
    participant TC as 原 Java TC
    participant DB as MySQL
    participant H as 原宿主 A / 接管 B
    RM->>S: TLS1.3 原 BranchReport
    S->>TC: 回环原帧（拒绝场景先门闩）
    TC->>DB: 实际 TLS 账号更新 branch_table
    TC-->>S: 原成功响应或 FailedStore(18)
    S-->>RM: 成功响应丢弃/持有后取消；拒绝原字节转发
    RM->>TC: 通过侧车唯一全局 Rollback
    TC->>H: 通过侧车回调同一原分支
    H->>DB: 数据库身份 TLS · 正常恢复/强杀接管
```

| 策略 | 故障 | 合格现场 | 事务 / 分支 / 报告 / 强杀接管 / 证据反例 |
|---|---|---|---|
| delayed | report_lost | [20261201_035635_e52d2091](20261201_035635_e52d2091/result.json) | 4 / 8 / 4 / 2 / 26 |
| delayed | report_cancel | [20261201_040446_0baf7fb1](20261201_040446_0baf7fb1/result.json) | 4 / 8 / 4 / 2 / 26 |
| delayed | report_reject | [20261201_040929_310c8bf2](20261201_040929_310c8bf2/result.json) | 4 / 8 / 4 / 2 / 26 |
| immediate | report_lost | [20261201_041414_cb9c8d8f](20261201_041414_cb9c8d8f/result.json) | 4 / 8 / 4 / 2 / 26 |
| immediate | report_cancel | [20261201_041953_d5ef3f2e](20261201_041953_d5ef3f2e/result.json) | 4 / 8 / 4 / 2 / 26 |
| immediate | report_reject | [20261201_042437_0f6aeca7](20261201_042437_0f6aeca7/result.json) | 4 / 8 / 4 / 2 / 26 |

六组覆盖 Rust 1.99.0/1.85.0 GNU、delayed/immediate、丢失/取消/明确拒绝、normal/recover，共 24 笔原 TC 全局回滚、48 分支、24 次报告与 12 次真实业务锁等待强杀接管。16 份真实成功响应被丢弃，其中 8 次在原成功响应持有期间取消 Try future，先确认原业务物理连接退休再释放侧车；8 份明确拒绝来自撤销实际 TC 账号 branch_table UPDATE 后的 MySQL 1142 / FailedStore(18)，恢复原权限后完成同一原分支。没有伪造成功/失败回执，没有重放 Try、Begin/End 或报告。

实际 TC 前端 TLS1.3 共接受 91 条连接，原注册分别解释 5 次额外 TM 重注册和 2 次额外 RM 重注册；13 条连接实际使用预批准接管证书 B。60 个 TC 拒绝场景产生 776 条握手/身份拒绝记录。每条接受连接均有批准身份、精确资源注册、原帧、关闭和实际转发字节核对；未注册接受通道、TM 错用 B、额外私钥挂载均由独立反例拒绝。TC 原明文端口未发布，原 Java JAR 未改。

数据库分离授权实际核对 972 项权限探测，其中 648 项拒绝；24 次跨角色口令拒绝、60 次数据库 TLS 启动拒绝通过。96 次健康转换、60 项标准 GNU 组件、372 个只读探测会话通过。156 项重算目录摘要后的证据反例已再次实际复核，涵盖原响应/拒绝类型/重放/空回滚、TLS 身份/字节计数/未注册通道及角色材料泄漏。包含真实口令的负面副本只保留在 D 盘自有目录，不纳入 Git。

本轮 Rust 改动仅涉及测试侧车和故障组件：先解析完整原帧再转发，按原连接与请求 ID 关联，丢弃成功响应时同步退休另一方向，字节核算只计实际转发；默认路径仍保留截断帧检查。新增三项帧级异步测试覆盖错误连接/请求 ID、取消释放和原明确拒绝，Windows 双工具链各 3 passed / 0 failed / 0 ignored，GNU 双工具链每组实际运行共 36 项。相关 Windows/GNU 严格 Clippy 均通过。生产 Rust/Cargo 897 文件与 4fa072c7a79fd6515dc31a6d5b27822c1b7a2773 字节相同，未修改 Cargo 或依赖。本轮未重跑完整工作区和 AT/XA。

新侧车无报告故障的[独立默认回归](audit-20261201/default-sidecar-regressions.json)包括 Rust 1.99 delayed 提交正常宿主、Rust 1.85 immediate 回滚强杀接管，共两笔事务、四分支、三次报告和一次接管；另保留单笔丢失烟测。它们不计入六组 24 笔验收。最后一组实际事务完成后，D 盘空间不足导致负面证据复制中断，[失败日志](audit-20261201/matrix-postcopy-space-failure.log)完整保留。仅对停止且无活动挂载重叠的自有文件做无损压缩并逐字节 SHA 复核，然后复用原现场补完反例；没有重新执行事务。跟踪容器共 391 个，含六组合格运行、烟测和两个默认回归，均按完整 owner 标签独立复查为空。中断的反例副本和私有运行材料继续保留。

运行源码快照保持执行时的原字节，事后独立验收源码单独列入[摘要清单](audit-20261201/post-runtime-sources.json)，均与当前源码及封存副本对应。当前验收命令：

```powershell
python -B tools/formal-source-junit/verify_tcc_tc_mtls_fault_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls-faults/audit-20261201 --controls
```

续跑使用 tools/formal-source-junit/tcc_tc_mtls_fault_matrix.py；它复用已完成且可独立复核的运行现场，只执行缺失策略。--controls 依赖本机 D 盘保留副本及 D/E 盘原运行材料。历史增量按对应提交和冻结源码复核，不降低当前源码摘要检查。

这是测试侧车前端的联合事务证据，侧车尚未作为生产发布品交付。数据库夹具仍共享客户端证书，测试生产者保留 root 观察连接；本轮只覆盖预批准 A/B 接管。在线 CA/服务端证书生命周期、保留、长期负载、完整 TC 数据库故障、安全/生产总门禁及 WP05/WP07/Phase4、Phase5–7 继续开放；Phase5 未提前启动。
