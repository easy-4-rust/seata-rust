# Axum 事务上下文接入

`seata-axum` 把[框架无关的 HTTP 传播](http-xid-propagation-guide.md)接到 Axum 的实际请求生命周期，按[正式契约](axum-http-propagation-contract.md)实施。应用不必手工把完整头集合复制成字符串/字节向量。

1. 在应用根显式依赖 `seata-axum`，保留现有 SDK 根补丁及部署配置；Web 依赖只随此适配器引入。
2. 对实际业务 Router 安装 `middleware::from_fn(AtContextMiddleware::handle)`。认证/入口授权层必须在外层先执行；最后一次 `.layer(auth_layer)` 会包住先前的传播层。实际层序仍需用应用测试确认。
3. handler 中使用 `RootContext::current()` 获取 Participant；在该 Future 内调用已有数据库/ORM 用例。没有 XID 时返回 None，不沿用上一请求或调用者外层身份。
4. 出站请求在发送前调用 `HttpXidHeaders::inject(request.headers_mut())`。当前身份替换全部旧 TX_XID；无当前身份则删除旧值。其他头及重复值保持，不要求 HeaderMap 跨字段枚举顺序不变。
5. 保留现有网络超时、TLS、请求/响应预算和错误处理。该适配器不会发 HTTP、重试业务、取得 Launcher 或把 HTTP 状态转成 TC 事务结果。

```mermaid
sequenceDiagram
    participant Peer as 已认证的上游
    participant Auth as 现有认证层
    participant Scope as Axum AT 中间件
    participant Handler as 业务 handler
    participant Next as 下游 Java/Rust
    Peer->>Auth: 原 TX_XID
    Auth->>Scope: 已授权的原请求
    Scope->>Scope: 枚举全部字段并校验
    Scope->>Handler: Participant / 无事务作用域
    Handler->>Handler: 原数据库/ORM 用例
    Handler->>Next: 类型化 inject 后的一次原业务请求
    Next-->>Handler: 业务响应或未知网络结果
    Handler-->>Scope: 原响应
    Scope-->>Auth: 恢复外层上下文
```

入站返回的固定 JSON 错误码为 duplicate_transaction_identity、invalid_transaction_identity、unsupported_transaction_branch_type 或 unsupported_global_lock，状态 400，不包含原 XID、头值或正文。出站集合满时是独立 HeaderCapacity 错误；字段内容不变，调用方负责业务错误映射，不应盲目重发请求。

校验边界是框架解析后的 HeaderMap；Hyper 按 HTTP 语法解析字段行 OWS，本组件不额外 trim、拼接或解码身份，也不声称还原原始字段行。`X-TX-XID` 仍不是传播别名；代理是否转发下划线头必须在真实部署确认。

上下文只覆盖 handler Future。spawn、脱离请求的后台工作及响应体流的后续轮询不自动继承；如确有需要，显式 capture/scope 并继续只保留 Participant。取消和 panic 清理上下文不等于数据库已回滚，业务仍须沿已有 Unknown/持久恢复协议核对。

源码、真实 Router/TCP、原 Java TC/HTTP/RM 与 rbatis/MySQL 的执行范围在[证据](evidence/java-rust-http-axum/README.md)中分别列出。框架接入不替代生产认证/TLS、完整写入器准入、公开有变化 COMMIT、完整 WP05–07 或后续阶段验收。
