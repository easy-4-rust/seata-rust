# XA 联试的类型化 TM 结束结果

事实源为 Phase 4、ADR-0008 及既有 Linux XA 回调故障契约。上一轮的 initial_global_status=None 没有保留具体 TmError，本增量如实记录真实返回变体、完整响应可选字段和固定操作指标；不修改生产 API、错误语义、协议或默认配置。

每个原 Begin/XID 的单次结束返回后、任何终态等待前，记录 Observed、UnknownOutcome 、DefiniteRejected 或 ProtocolFailure，保留原操作/XID、实际状态码、Failed 前缀/消息/异常码，以及未知调用的原请求号和写后不确定标志。其他错误不得静默混成 UnknownOutcome。记录开始/结束操作指标与相反方向指标，成功、拒绝、未知只能各自增加一，active 归零；写后 ProtocolFailure 增加 unknown=1 和 protocol_errors=1，保留 reason、may_have_effect 及真实可选 source，不伪造缺失来源；无隐式换向或全局 End 重放。

保留 15 秒基线；另以独立夹具配置 5 秒和 30 秒 TM 请求预算观察短等待与较长等待的实际差别。业务/回调期限和原 TC 重试策略保持。每个预算都运行双 Rust、正常/重复/回复丢失及双方向十二笔原 TC 事务；每个包分别核验，不能把多个预算或单位测试混成一笔事务。未出现的错误类别须如实标明，不以构造的单元错误伪称原 TC 覆盖。

原始 TM 帧必须匹配原 XID/操作/请求号，Observed 对应原 Success 状态，DefiniteRejected 对应原 Failed 前缀与完整可选消息，UnknownOutcome 保留写后不确定且不冒充已确认响应；晚到原响应单独保留。关联键必须含原连接及请求号，并位于原请求实际发送之后；只能以首个因果匹配响应核对返回类型。写入前的旧响应及已结算后的多余响应保留为未关联/迟到帧，不得补成当前权威响应；同请求号的新连接响应须证明先重新登记，保留为迟到未关联帧，不能覆盖原调用类型或冒充第二次 End。错误响应类型即使含 Failed/Finished，也不能当成明确拒绝：保留原 code，不改写为预期响应类型，并证明 ProtocolFailure 与协议错误指标一致。即使返回 Failed/Finished，也不得据此推断原事务无副作用；最终方向继续由原 TC 成功日志、原分支回调及物理状态共同证明。

验收保留旧包缺少类型观测的失败对照、格式单元测试、双工具链及受影响严格检查，重算 catalog 后篡改类型、前缀、请求号或指标须拒绝。其余 Linux XA 崩溃/TLS/权限、完整 Phase 4、AT/WP07 和后续阶段仍开放。
