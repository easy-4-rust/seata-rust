# 显式 XA 宿主

默认构建及省略模式的配置仍使用 AT。需要 XA 时显式构建：

```powershell
cargo +1.85.0 build --locked -p seata-mysql-rm-host --features xa
```

[XA 配置示例](host_config.xa.example.json) 使用 `transaction_mode: "xa"`，省略 AT 专用的 `database.jdbc_profile` 和 `at_permissions`。XA 至少需要两个数据库池槽；未编译 xa 功能、跨模式配置、未知模式或无效预算都在静态加载阶段拒绝。旧 AT 文档和示例继续按原方式运行。

客户端 JSON 选择 `rm`，明确选择 plaintext 测试策略或配置匹配的 TC mTLS 材料。宿主不接受明文口令或令牌：从部署凭据渠道设置配置中引用的环境变量。示例字段、证书 SAN、目录、用户和预算须替换成实际部署值；示例本身不是生产准入结论。

预先部署 seata-db-mysql 的 014–018 五张 XA 协议表，并创建独占日志父目录。宿主不会迁移或补写记录。数据库须支持 detached XA，开启要求的持久 InnoDB 提交策略，并允许校验协议表的真实结构、触发器和跨 schema 外键。选定 MySQL profile 的 [XA 分离授权模板](../../deploy/mysql/README_XA.md) 已有真实组件及原 TC 联试证据；完整生产授权门禁继续验收，不能把 AT 授权模板直接当作 XA 权限清单。

XA 启动在登记资源前进行有界只读绑定检查；后续同一数据源周期重检。缺表、结构损坏或连接失败会使 `/readyz` 返回 503，恢复有效绑定后同 PID 可恢复 200。状态只说明登记与绑定就绪，不证明业务已提交或恢复已完成。指标保留通用连接、RM 分支与调用计数，不把 AT Undo/一阶段计数当作 XA 业务证据。

生产者通过正式 MySqlXaResourceManager 获取原登记并 Prepare；正常宿主接收原 TC 回调，或重开同模式、同资源的旧 Pending 日志继续恢复。每个接管实例必须保持原模式、资源、数据库身份和日志归属；不要为未完成日志切换 AT/XA 模式，也不要让两种模式共用接管实例。宿主没有业务 DML 接口，不重放业务或全局 End。

静态部署检查继续使用 `--check-config`，成功不访问数据库/TC 或打开分支日志。TC mTLS、数据库 TLS、日志及正常停止的既有配置方式不变；本轮 XA 原 TC 联试使用显式回环测试策略，不能代替完整 XA TLS、权限或生产部署验收。实际证据见 [XA 宿主验收](../../docs/phase-4/evidence/xa-linux-normal-host/README.md)。

可选 [XA 权限健康采样](README_XA_ACCESS.md) 在启动及周期 readiness 中检查固定二阶段权限；[数据库双密码轮换](README_XA_CREDENTIALS.md) 说明部署凭据切换和原日志接管顺序。两者均不改变默认 AT 或代替完整生产验收。
