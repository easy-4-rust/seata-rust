# Axum HTTP AT 传播适配

对应架构 §5.2 P0 RPC 传播、既有 HttpXidPropagation 契约及 ADR-0008。新增独立 `seata-axum` crate，固定 Axum 0.8.9；不把 Web 依赖加入 TM、RM 或客户端的默认依赖，不改变 Java 原 TX_XID、错误/未知结果、事务提交权限及现有业务 COMMIT 门禁。

## 接口与边界

`AtContextMiddleware::handle` 供 Axum middleware::from_fn 使用，必须部署在现有认证/入口授权之后、业务 handler 之前。它枚举 HeaderMap 全部原头值，复用核心 extract 校验，不取第一个身份、不拼接、不裁剪、不解码。重复 TX_XID、非法文本、非 AT/重复分支类型及 TX_LOCK 在 handler 和请求体业务消费之前返回 400。响应只含固定机器码，不回显原头、XID 或底层错误。

成功请求在 RootContext::scope 内构造并轮询后续 handler Future；只取得 Participant，无全局结束权，不能创建 Launcher 或重新建立全局期限。缺头请求显式运行在无事务作用域中。返回、业务错误、取消和 panic 自动恢复调用者外层上下文；并发请求不串扰。spawn、响应体流的后续轮询及脱离 handler 的后台任务不自动继承，需显式 capture/scope；不得宣称整段流的事务已完成。

`HttpXidHeaders` 提供原生 HeaderMap 的 extract/inject。出站 inject 在实际发送前的当前业务作用域调用，替换全部旧 TX_XID，无事务则删除旧身份；模式验证复用核心规则，其他头的原始值和重复值保留，不保证 HeaderMap 的跨字段枚举顺序。失败时头集合内容保持不变。HeaderMap 满且需要新身份时返回独立 HeaderCapacity 错误，不 panic、不先删除旧身份。它不发送 HTTP、不重试请求，也不把任何 HTTP 状态当成 TC 全局结果。

新错误只包装既有固定传播错误及 HeaderCapacity；调用方负责映射出站业务失败。入站拒绝和认证失败的先后必须由实际 Router 层序验证，传播组件本身不签发认证身份。

## 验收

1. 新 API 缺失的 RED 与网络/依赖失败区分；固定依赖并对照两个 Rust 版本。
2. 真正 Axum Router 覆盖正常/无头、重复/合并/无效值、模式字段、业务未执行、请求体未消费、认证先行、外层恢复、并发、取消/panic 与 spawn/流边界。
3. 类型化出站头验证替换全部旧值、无上下文清理、其他字段/重复值保持、失败不修改和满集合无 panic。
4. 实际回环 TCP 验证 HTTP 头，不以 oneshot 或静态类型替代网络证据。
5. 固定原 Java TC/RM、真实 rbatis/MySQL 与 HTTP 路径实际串联新 Axum 入站及类型化出站；同库同行/不同 schema、提交/回滚、Java 本地失败与成功响应丢失。保持原一次性 Begin/End/Register、Undo/SHA、原分支及原全局身份，未知请求不得自动重放。
6. 双 Rust 定向与受影响回归、严格检查、执行源/原头/进程身份/数据库独立核对及反例验证。

本增量不替代生产入口认证/TLS、代理允许下划线头的部署、完整写入器准入、WP05–07、公开有变化 COMMIT 或后续阶段验收。
