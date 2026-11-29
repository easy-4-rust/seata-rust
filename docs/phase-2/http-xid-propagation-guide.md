# HTTP 业务事务传播

`seata_tm::HttpXidPropagation` 适配已有 HTTP 框架的原始头集合，使用原 Java Seata 的 `TX_XID`。它处理业务请求上下文，不是 TC 的 Seata V1 帧传输器。正式要求见[契约](http-xid-propagation-contract.md)。

服务端先执行现有认证和入口授权，再枚举**全部头值**，把原头名和字节借用传入 scope。不要只取第一个 `TX_XID`，也不要先把重复值拼接、裁剪或 URL 解码。

```rust
use seata_tm::{HttpXidPropagation, RootContext};

// headers: Vec<(String, Vec<u8>)>，由实际 HTTP 框架提供全部字段。
let response = HttpXidPropagation::scope(
    headers.iter().map(|(name, value)| (name.as_str(), value.as_slice())),
    || async {
        let participant = RootContext::current();
        // 在此创建并执行已有业务 future；participant 不拥有全局结束权。
        handle_business(participant).await
    },
).await?;
```

没有事务头的请求会在无事务作用域内执行；退出后自动恢复调用者的外层作用域。取消、panic 和业务错误同样清理。`tokio::spawn` 不自动继承；需要时使用 `RootContext::capture` 和 `RootContext::scope` 显式传递 Participant。

客户端必须在实际业务上下文内、发送前调用 inject，再把结果写回 HTTP 框架的请求头：

```rust
use seata_tm::HttpXidPropagation;

HttpXidPropagation::inject(&mut headers)?;
// 全部旧 TX_XID 被替换；当前没有事务时旧 TX_XID 被删除。
// 将 headers 写回请求对象，然后通过现有 HTTP 客户端发送。
```

本配置拒绝重复身份、逗号合并值、空值、控制字符和非 ASCII 身份。协议层的 `Xid` 仍允许其原有 UTF-8 值；此 HTTP 文本适配器不会通过转义改变身份。`TX_BRANCH_TYPE` 仅允许单个精确 `AT`，`TX_LOCK` 尚未实现，出现时明确拒绝。错误不包含原 XID 或请求头值。

`X-TX-XID` 是 Java 日志 MDC 的键，不能替代传播键。部分代理默认过滤带下划线的头，部署时需核对原 `TX_XID` 是否到达服务端；不要另造别名让两端读到不同身份。远端收到 XID 只代表事务关联，不授予 Launcher 能力。

本组件没有创建 Axum/Tonic 自动中间件，也没有更改全局事务期限、重试策略或默认关闭的有变化 COMMIT。早期回环 HTTP 互通与文件传递的数据库同 XID 联试是两组独立证据；新增[实际 HTTP 与数据库串联现场](evidence/java-rust-http-global/README.md)已由双版本完成 16 笔全局事务、28 个真实分支和四次原 200 响应丢失补偿。该所测配置的串联不代替框架自动配置、认证/TLS 或完整生产部署验收。
