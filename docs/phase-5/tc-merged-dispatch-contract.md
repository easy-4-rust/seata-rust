# Phase 5：原生平面合并请求执行

原 Java 2.5 MergedSendRunnable 实际发送 oneway MergedWarpMessage，并在 ClientOnResponseProcessor 等待 MergeResultMessage。此前真实 SDK RED 已记录原帧和零全局副作用。本增量按此例外扩展，普通 oneway 仍不授予回复能力。

1. 只允许已注册身份的平面 MergedWarpMessage，最多 128 个子请求；必须有一一对应的完整有符号 msgIds。空批次、重复/父子碰撞/历史重用编号、嵌套合并、注册/结果/未实现子类型和超预算在业务写入前拒绝。
2. 同一会话原子预留父/全部子编号，计入原总请求预算。子请求沿原登记身份/资源范围按原序独立执行；不把合并称为数据库原子事务。明确拒绝返回对应子响应；任何未知结果关闭父通道，保留已持久副作用，不伪造整批明确失败。
3. 子操作 ID 绑定原持久连接/父编号/子编号，摘要绑定原父帧摘要、有符号子编号及顺序；原存储回执和发号校验继续适用。回包为同一父编号的 MergeResult，数量/响应族/分支身份逐项匹配。
4. 传输层只为原 MergedWarp oneway 提供匹配 MergeResult 的回复例外；普通 oneway、错误响应族或形状继续拒绝。双向请求编号空间仍隔离。
5. 原 Java 2.5 SDK 的无合并及默认合并配置实际 Begin/Commit/Rollback/Status 通过，补并发多子请求与关联检查；双 Rust 工具链和受影响回归提供证据。原 Java RM、Go、动态资源/更多信封和完整协议仍按后续实际联试补齐。
