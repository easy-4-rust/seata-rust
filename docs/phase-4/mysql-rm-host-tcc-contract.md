# 正常 MySQL RM 宿主的显式 TCC 业务绑定

延续架构 Phase4、V1 WP07 和正式 TCC 契约。新增可选 tcc 宿主能力，不改变默认 AT、XA、Java Undo 或原 TCC Fence/上下文格式。

1. 宿主提供显式 Tcc 模式和受 feature 控制的程序化业务绑定。应用拥有真实 TccBusinessAction 实现，通过有界 HostTccAction 列表交给正常宿主；不从 JSON 构造业务代码，不提供默认空动作。静态 TCC 与显式 context_reporting 可共存于同一 TCC 宿主。
2. TCC 配置使用专门的静态加载入口并要求至少两个数据库池槽，默认 CLI/加载入口明确拒绝要求业务代码的 TCC 启动。拒绝跨模式 AT/XA 专用配置、空列表、超过十六个动作、无效/超过 512 字节的名字、不可完整广告的分隔符及重复精确动作名；拒绝发生在数据库/TC/日志 I/O 前。原 start/start_controlled 对 TCC 配置仍须明确拒绝，不能忽略绑定要求。
3. 新增只读 TCC 数据源绑定检查：原操作期限内独占连接检查物理实例、019 Fence、约束与提交持久性；有动态报告资源时额外检查 020 上下文表。回滚并退休连接，不写 Fence/业务、报告、提交或调用业务动作。缺表、损坏、锁等待超时/取消须拒绝并退休连接，随后有效检查可继续。
4. 正常宿主在资源登记前执行绑定检查，并把相同 schema 要求用于周期 readiness。多动作只广告原精确名字和 TCC 类型，复用正式 MySqlTccResourceManager、SeataClient、持久日志和关闭/取消控制；不能将 TCC 指标伪装成 AT Undo/一阶段指标。
5. 原 TC 实际提交/回滚和宿主 Pending 强杀接管，至少两个不同动作和静态/上下文报告配置；原 XID/branch、动作参数、Fence/业务原子终态、原报文、原日志及实际进程独立验证。业务动作仅使用原 TccTransaction，宿主不重放 Try、Begin、登记或全局 End，不清理终态 Fence 来允许迟到 Try。
6. 双 Rust 1.99/1.85 验证默认功能、TCC/XA 功能组合、静态零 I/O、取消/关闭、绑定损坏 503/200 和原 TC 接管；既有 AT/XA/Undo 门禁保持。保留反例失败及独立验证器，不以编译、配置成功或目录存在代替运行证据。

本增量不代表任意业务动作、全 TCC 权限/TLS/负载/清理策略或完整生产门禁完成。应用须保持原动作名、实现语义、context_reporting 配置、数据库和日志归属，不能将未完成的 AT/XA/TCC 日志混用。完整 WP05/WP07/Phase4 及 Phase5–7 保持开放。
