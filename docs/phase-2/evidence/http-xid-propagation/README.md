# HTTP XID 传播组件验收

对应原架构 §5.2 P0「跨 Rust/Java RPC 传播」。正式 TM 新增 `HttpXidPropagation` 和独立错误类型，没有新增 HTTP 框架依赖或改变 TC 传输协议。[契约](../../http-xid-propagation-contract.md)、[接入说明](../../http-xid-propagation-guide.md)、[固定现场](20261130_020625_2f0ca5cc/result.json)。

入站使用原 Java `TX_XID`，只产生 Participant，业务 future 在作用域内创建；无头请求清空外层身份再恢复。出站替换全部旧 XID，无当前事务时清理旧头。重复/合并、无效文本、非 AT 类型或未支持的全局锁模式明确拒绝，错误不泄漏身份。现有 UTF-8 协议 XID 类型保持原语义，HTTP 文本配置只接受可打印 ASCII。

```mermaid
sequenceDiagram
    participant R as Rust 请求作用域
    participant J as JDK HTTP / 原 Java 拦截器
    participant P as Rust HTTP 参与方作用域
    R->>J: 原 TX_XID（inject）
    J->>J: 原 preHandle / RootContext.bind
    J->>P: 原 TX_XID（实际 Java HttpClient）
    P->>P: extract / Participant / scope
    P-->>J: 原身份结果，恢复外层作用域
    J-->>R: 原身份结果
    J->>J: 原 afterCompletion / 清理单线程工作器
```

Rust 1.99.0 / 1.85.0 各执行四次真实 HTTP 往返，涵盖大于 2^53 的编号、大小写与 `%3A` 原值、小写头名、无事务清理及后续请求。原 Java pin 为 `cba73e180fd8896a99df6415b859d275122feaa7`，HTTP 拦截器、HandlerInterceptorAdapter、XidResource 直接从该 pin 的源码编译；RootContext 来自原 seata-core JAR。使用 JDK 17 和已缓存、原构建 BOM 指定的 Spring 5.3.39 依赖。完整源码、依赖 SHA、class-load 来源、双方原 HTTP 请求/响应和 Java 工作器清理事件保存在现场。

Java Servlet 请求桥只把实际 JDK HTTP 请求头交给原 `preHandle`/`afterCompletion`，没有替代原事务绑定或清理逻辑；没有启动 Spring 容器。HTTP 编解码和监听仅为传输夹具，不计作正式 HTTP 服务器实现。

正式 Rust API 的六项目标测试覆盖长度、重复/合并字段、无值及模式拒绝、错误脱敏、出站原子性、工厂时序、交错 future、取消/panic 和 spawn 不继承。另通过正式 TM 与真实 TCP 对端证明：Launcher 的出站身份经入站后降为 Participant，显式 Begin 被本地拒绝，参与方 Commit/Rollback 均不发包，原 Launcher 只发送一次真正的全局结束。

[真实产品反例](20261130_020625_2f0ca5cc/mutants/result.json)在独立 D 盘副本实际改写三类生产逻辑：接受重复 XID、保留旧出站身份、无头时继承外层身份。双版本共六次均编译成功，目标运行断言失败；每个版本隔离副本修改前及恢复后均六项通过。它们不是仅改证据或编译失败的反例。根工作树未施加反例修改。

每个工具链执行完整 `--workspace --all-features`，实际 **927 passed / 432 ignored**；TM 全目标严格 Clippy 和默认功能测试通过。ignored 项没有被计作通过的真实数据库测试，本次没有执行新 TC 或数据库事务。

本项完成 HTTP 传播原语和所测 Java 原拦截器互通。现有[数据库同全局事务证据](../java-rust-same-global/README.md)仍使用文件信号；不能把两组独立现场合称 HTTP 业务数据库全链路验收。框架自动中间件、认证/入口授权、代理头策略、全部写入器、公开有变化 COMMIT、完整 V1/WP05/WP07 与后续阶段保持开放。

复核：`python -B tools/formal-source-junit/validate_http_xid.py docs/phase-2/evidence/http-xid-propagation/20261130_020625_2f0ca5cc`。原生运行器为 `http_xid_native.py`，真实产品反例运行器为 `http_xid_mutants.py`；需要既有固定 Java 源码、已缓存依赖和两套 Rust 工具链，不会自动安装工具。

历史目录 20261130_015550_4e2958f1 保留格式修正前的完整运行；其源码导出顺序与最终 rustfmt 结果不同，不能通过当前源码严格核验。最终验收以上述新现场为准。
