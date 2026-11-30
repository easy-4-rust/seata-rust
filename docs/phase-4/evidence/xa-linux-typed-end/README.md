# GNU / Linux XA 类型化结束结果

对应[增量契约](../../linux-xa-typed-end-contract.md)、[机器状态](../../linux-xa-typed-end.json)及原 Phase 4/ADR-0008。测试现在直接匹配真实 `TmError` 变体，并在原 End 返回后、终态等待前记录原操作、XID、可选响应字段和只读 TM 指标。`initial_global_status=None` 继续保留旧含义，不能据此推断错误类别。

## 正式结果

| 原 TC 现场 | TM 请求预算 | 已观察响应 | 未知结果 | 写后协议失败 | 明确拒绝 |
|---|---:|---:|---:|---:|---:|
| `20261130_163011_be991ed0` | 5 秒 | 8 | 2 | 2 | 0 |
| `20261130_163011_cbe288b9` | 15 秒 | 8 | 4 | 0 | 0 |
| `20261130_163011_4d35b6e0` | 30 秒 | 8 | 0 | 0 | 4 |

每包分别覆盖 Rust 1.99/1.85 GNU ELF、提交/回滚和正常/重复回调/回复丢失，共十二笔，合计三十六笔原全局事务。以上是本次实际观测，预算不保证每次重放产生同一错误分布。业务/回调期限和 TC 重试策略没有随请求预算改变。

每个调用只使 observed、tc_rejected、unknown 三个结算指标之一增加一，active 归零，相反方向及未发送/本地拒绝/取消指标保持零。两个 ProtocolFailure 同时使 unknown 和 protocol_errors 各增加一；因此 unknown 指标总数为八，不等同于六个 UnknownOutcome 变体。四个 Failed 响应保留真实状态、异常码和消息，不能从 Failed/Finished 推断原操作未生效。

原事务最终方向另外由原 TC 分支及全局成功日志、原回调、原生 XA 命令、014–018 表、物理业务和 CRC 日志核对。每笔只有一次全局 End，原生 START/END/PREPARE/结束各一次；不是把初始错误改写成成功。固定原 JAR/驱动、Linux 内核 PID、UID 65532、只读根、capabilities、网络命名空间和清理均经独立验证。没有新增 Windows TC 事务，本轮也没有重跑完整 Cargo 工作区。

## 响应关联与实际异常

本次两个回滚请求收到原 code 8 提交响应，Rust 实际返回 `ProtocolFailure`，保留 `may_have_effect=true`、静态 reason、原请求号与真实 source_unknown；不将其改写为回滚响应或 DefiniteRejected。正式包还保留了一条当前请求发送前到达的旧结束响应。

关联必须同时满足原连接、原请求号和发送后的因果顺序；只用首个匹配响应核对实际返回。原始多余帧全部保留。诊断包还实际出现过重新登记后新连接上的同号迟到响应；它不能覆盖原调用结果。`audit/causal-wire-observations.json` 分类正式包全部结束响应，原帧仍是事实来源。四项解析测试覆盖写入前旧响应、错误首响应后又到正确响应、重连同号不能充当权威响应及协议失败后的迟到响应；不把合成解析测试算作 TC 事务。

## 验证与反例

`audit/matrix-verification.json` 对三个完整包分别执行原物理/帧/环境验证，要求预算齐全、三十六笔和相同源码字节。原包前后基线通过，重算 catalog 后的语义削弱全部拒绝：公共 XA 十四项、回调故障十四项、类型追踪十八项。后者覆盖关闭追踪选择、实际容器预算缺失、类型/XID/请求号、状态/前缀/消息、源不确定性、活动/相反方向/结算和协议错误指标。反例目录保留于 E 盘，报告见 `audit/*controls.json`。

两版 Windows 类型记录测试各二项、XA 组件各五项通过；两版 Windows XA 全目标和 GNU live_xa_java 目标严格检查通过。测试记录保留 None、空消息和非空消息，以及缺失协议来源时不伪造请求号。`audit/xa-typed-end-causality-red.log` 用封存旧验证器实际复现新解析断言失败，修正后四项通过。更早的旧包缺失类型观测拒绝也保留。

## 诊断保留与范围

九个中间包按 `160922/160923`、`161950`、`162526` 三组保留：第一组缺少 ProtocolFailure 记录，后两组揭示新连接迟到回复及写入前旧回复。其运行结果不替代最终来源一致的验收，不叠加到上述三十六笔通过数量。九包原 catalog 和封存源码完整性检查见 `audit/diagnostic-integrity.json`；不能用当前工具的来源断言跳过来冒充正式通过。

`audit/actual-container-cleanup.json` 重新查询十二个现场各自 owner，确认实际无自有容器残留。D/E 原数据库、日志、二进制和反例仍保留。源 ZIP 包括执行时的契约、运行器、验证器与解析测试；补充审计工具另外封存，不冒充运行前输入。

生产 Rust、依赖、迁移、公开错误语义和默认请求预算未改。Linux XA 崩溃、TLS/权限、生产拓扑、完整 Phase 4、全部 SQL/写入器、WP05/WP07 和 Phase 5–7 继续开放。

## 重放

构建两版 GNU `live_xa_java` 后，将实际 Cargo JSON 传给运行器；三个预算分别运行并使用新输出目录验证：

```powershell
foreach ($budget in 5000,15000,30000) {
    python -B tools/formal-source-junit/linux_xa_original_tc.py --callback-faults --typed-end-trace --tm-request-timeout-ms $budget --build-199 ABSOLUTE_199_JSON --build-185 ABSOLUTE_185_JSON --work-root E:/codex-builds
    if ($LASTEXITCODE -ne 0) { throw 'Owned XA matrix runtime failed' }
}
python -B tools/formal-source-junit/validate_linux_xa_typed_matrix.py docs/phase-4/evidence/xa-linux-typed-end/20261130_163011_be991ed0 docs/phase-4/evidence/xa-linux-typed-end/20261130_163011_cbe288b9 docs/phase-4/evidence/xa-linux-typed-end/20261130_163011_4d35b6e0
python -B -m unittest discover -s tools/formal-source-junit -p test_xa_typed_end_causality.py -v
```

历史固定目录的验证要求当前源码与封存字节一致。后续代码变化后，须对新现场验收，不能改写历史来源记录。
