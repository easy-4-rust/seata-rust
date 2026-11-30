# GNU / Linux 原 TC XA 回调故障验收

对应[故障契约](../../linux-xa-callback-faults-contract.md)与[机器记录](../../linux-xa-callback-faults.json)。生产 Rust、协议、迁移和默认特性不改；仅为夹具显式选择已有心跳，复用原有有界故障代理。

| 正式证据 | 实际结果 |
|---|---|
| `20261130_152906_b2ec64da` | 双 GNU × 双方向 × 正常/重复/回复丢失，共 12 笔原全局事务，含 8 笔故障和 4 笔正常回归。Linux TC 使用固定只读原 JAR/驱动；客户端实际 UID 65532、只读根、零 capabilities、no-new-privileges。 |
| 原帧/SQL/协议表/CRC 日志 | 原 Prepared 三分量、未提交业务、原 TC XA 登记/零 AT 锁、014–018 五表完整身份/版本/实例绑定逐笔核对。重复投递保留/释放相同原响应；截留后新连接重新登记，TC 重试同一分支。原生 START/END/PREPARE/结束各一次，无业务重放。 |
| `audit/native-heartbeat-observations.json` | 写空闲 3 秒、读空闲 60 秒；Prepared 屏障中先观察两角色 PING/PONG，再释放。重新登记后的 RM 会话也实际有心跳。没有延长业务、TM 或回调期限。 |
| [Windows 对照](../xa-managed/java-fault_20261130_152731_541772ad) | 同源、同心跳选择的双版本另 8 笔原 TC 故障事务通过既有独立验证。沿用原测试认证扩展，与 Linux 无认证扩展的原 JAR 现场分开计数。 |
| `audit/common-controls.json`、`fault-controls.json` | 两组各 14 项重算 catalog 后的证据削弱拒绝，原包前后基线通过。覆盖物理状态、原身份、代理 PID/退出、注入/投递次数、释放字节、截留/关闭、重新登记、心跳、TC 日志和原生重放。 |
| `audit/*proxy-tests*`、`*heartbeat-parser*`、`*old-parser*` | 原代理 12 项通过。原 Windows 验证器误拒绝合法 16 字节无正文心跳；原 Git 源的一项实际失败对照保留，修正后正向及三个拒绝边界共 4 项通过。心跳原事件保留，不当作 XA 业务消息。 |
| `audit/*native-*`、`*build-*` | 两版 XA 组件各 5 passed / 0 ignored；Windows XA 全目标和 GNU live_xa_java 目标严格检查通过。本轮没有重跑完整 Rust 工作区。 |

终态由原分支响应、固定原源码对应的 TC 分支/全局成功日志和物理事实联合证明，不从 Finished 或 TC 缺行推断成功。四个重新连接场景都未观察到初始全局权威状态，但此夹具没有记录完整类型化 TM 错误，不能把 None 一律称为 `TmError::UnknownOutcome`：三个 TM 流没有结束响应，另一个包含原失败响应。详见 `audit/initial-end-observations.json`；完整联合类型化错误追踪继续开放。

## 诊断现场

`20261130_151802_a8a0b7e5` 在首次回复丢失后未收敛，原 TC 日志显示新 RM 会话反复在 15 秒读空闲处关闭；旧夹具没有启用已有心跳。失败、原帧和持久数据保留，不伪造终态。

`20261130_152500_ca2945f2` 已完成十二笔运行，但短时重复投递在 3 秒空闲触发前结束，不满足心跳观察覆盖。跳过该已知覆盖缺口及变更驱动来源的诊断输出不作为验收。增加真实心跳屏障后完整重跑，正式包没有来源或断言跳过；上述额外诊断事务不叠加为最终通过数量。

## 配置与重放

公共默认保持不变。部署统一客户端时，可在实际 client JSON 的 `network.idle` 显式配置：

```json
{"writer_idle_ms":3000,"reader_idle_ms":60000}
```

写空闲心跳间隔应小于实际 TC 的读空闲阈值。15 秒是本固定实例的观察，不是所有 TC 的默认保证；心跳也不替代登记、认证或业务/恢复确认。

```powershell
python -B tools/formal-source-junit/linux_xa_original_tc.py --callback-faults --build-199 ABSOLUTE_199_JSON --build-185 ABSOLUTE_185_JSON --work-root D:/codex-builds
python -B tools/formal-source-junit/validate_linux_xa_environment.py docs/phase-4/evidence/xa-linux-callback-faults/20261130_152906_b2ec64da
python -B tools/formal-source-junit/linux_xa_evidence_controls.py docs/phase-4/evidence/xa-linux-callback-faults/20261130_152906_b2ec64da E:/codex-builds/common-controls-new
python -B tools/formal-source-junit/linux_xa_callback_fault_controls.py docs/phase-4/evidence/xa-linux-callback-faults/20261130_152906_b2ec64da E:/codex-builds/fault-controls-new
```

原运行输入/源码 ZIP、保留 ELF 摘要、构建输出和观察分别封存；运行后的验证器、反例工具与 Python 来源在 audit 单独归档，不冒充预先存在的输入。自有代理和容器均退出，按 owner 再次确认无容器残留；D/E 的数据库、日志、诊断和二进制保留。证据反例不计业务事务。

Linux XA 进程/数据库崩溃、TLS/权限、生产拓扑、完整 Phase 4、AT 公开有变化提交、WP07 与 Phase 5–7 继续开放。
