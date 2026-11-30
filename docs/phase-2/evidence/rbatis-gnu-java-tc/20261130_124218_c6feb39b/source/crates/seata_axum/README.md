# Seata Axum HTTP AT 传播

独立框架适配，不给 TM/RM 的默认依赖增加 Web 框架；复用正式 `HttpXidPropagation` 和 `RootContext`。只传播原 Java `TX_XID`，接收者为 Participant，不取得 Launcher 或全局结束权限，不自动重试 HTTP 或业务事务。

```rust
use axum::{middleware, routing::get, Router};
use seata_axum::AtContextMiddleware;
use seata_tm::RootContext;

let routes: Router = Router::new()
    .route("/context", get(|| async {
        RootContext::current().map(|context| context.xid().as_str().to_owned())
            .unwrap_or_else(|| "none".to_owned())
    }))
    .layer(middleware::from_fn(AtContextMiddleware::handle));
// 把已有认证/入口授权层包在 routes 外层，使其先于传播校验执行。
```

新层枚举 HeaderMap 的全部值，拒绝重复身份、非法文本、非 AT/重复分支类型和 TX_LOCK。无身份的请求清空外层上下文，业务 Future 返回、取消或 panic 后恢复外层。拒绝返回固定机器码的 400，不回显原值。HTTP 字段名大小写由 HTTP 规则处理，框架给出的字段值是适配边界；Hyper 对标准字段行 OWS 的解析不是本组件额外裁剪或恢复原始字段行。

出站在业务上下文内、实际发送前使用 `HttpXidHeaders::inject(request.headers_mut())`，替换全部旧身份；无上下文时删除旧身份。它支持原生 `http::HeaderMap`，可与使用同一 http 1.x 类型的客户端组合，不发送请求。模式/容量拒绝时字段内容保持，其他头的原始值及重复值保留。出站错误由业务层分类，不能从 HTTP 状态推断 TC 结果。

作用域只覆盖 handler Future。`tokio::spawn`、后台任务和响应体流后续轮询不自动继承，需要时显式 `RootContext::capture/scope`；不要把流开始发送或 HTTP 200 当成事务提交证明。

Axum 0.8.9、http 1.5.0 固定版本，Rust 基线 1.85。服务端认证、TLS、请求头/体预算、超时、代理是否允许下划线头，以及业务事务停止策略由现有应用配置。新 API 不改变默认有变化 COMMIT 门禁。详见[契约](../../docs/phase-2/axum-http-propagation-contract.md)及[接入指南](../../docs/phase-2/axum-http-propagation-guide.md)。
