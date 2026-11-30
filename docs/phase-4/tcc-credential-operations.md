# TCC 数据库凭据轮换操作

适用于显式绑定业务动作的正常 TCC 宿主，契约见 [TCC 双口令轮换](mysql-rm-host-tcc-credentials-contract.md)。这是现有配置与新进程接管流程；应用启动使用 `MySqlRmHost::start_tcc`，默认无业务动作 CLI 不能代替应用。TC 传输证书和数据库凭据独立管理。

```mermaid
flowchart LR
    A[核对账号、授权和原日志位置] --> B[运维身份建立双口令重叠]
    B --> C[分发新秘密并验证新建 TLS 连接]
    C --> D[停止原宿主，保留 Pending 与数据库状态]
    D --> E[新宿主用原资源、数据库、日志接管]
    E --> F[所有消费者迁移完成后退役旧口令]
    F --> G[新建连接确认旧拒绝、新接受]
```

1. 分别核对 Try 写入器、原 RM、接管 RM、TC 的账号归属。本流程只轮换两个 RM 账号，保留 TCC 业务 CRUD、Fence 状态列与上下文读取的既有窄权限、X509 要求和认证插件，不给 RM 增加账号管理权限。轮换由独立运维身份执行。
2. 对每个 RM 账号设置独立的新秘密并保留当前口令作为次口令。由秘密管理渠道分发，禁止将实际口令写入版本库、工单或公开命令日志。以下仅示意 MySQL 语法：

```sql
ALTER USER '<RM_ACCOUNT>'@'<HOST_SCOPE>'
  IDENTIFIED BY '<NEW_SECRET>' RETAIN CURRENT PASSWORD;
```

3. 分别用旧、新口令新建 `VERIFY_IDENTITY` 且带客户端证书的连接，核对 `CURRENT_USER()`、物理实例、数据库和会话 TLS。既有连接存活不能证明新凭据可用。继续使用原数据库、精确动作名、上下文报告策略、日志路径、预算与 TC 信任设置。
4. 在重叠窗口内停止并替换应用宿主，确保原日志只有一个进程拥有。保留 Pending、Fence、上下文和业务状态；不清空日志、不重新执行 Try、不重新 Begin/Register/Report。正常关闭或故障强杀后的恢复按原二阶段回调进行。新秘密通过原 `password_env` 指定的环境变量提供；配置文件路径或环境发生变化不会给已运行进程隐式热更新。
5. 所有消费者迁移完成并验证新连接后，由运维身份退役次口令；对两个账号分别验证旧口令真实拒绝、新口令仍接受：

```sql
ALTER USER '<RM_ACCOUNT>'@'<HOST_SCOPE>' DISCARD OLD PASSWORD;
```

6. 退役不会自动撤销已有连接。本联试为证明恢复边界，先强杀旧宿主，再退役旧口令并尝试旧配置启动：必须停在 `database_connect`，原 Pending 和物理状态保持，再由新口令宿主完成原分支。该顺序不表示生产环境可以在消费者迁移前退役口令。
7. 失败时保持原状态并定位认证、信任链、授权或实例绑定问题；不得通过关闭 TLS、扩权或重建分支绕过失败。只有仍处于计划内的重叠窗口且经过实际新建连接验证，才回退到旧凭据。测试结束恢复原口令只是夹具复位步骤，不是生产轮换策略。

语法与权限依据：[MySQL 8.4 ALTER USER](https://dev.mysql.com/doc/refman/8.4/en/alter-user.html)、[账号管理权限](https://dev.mysql.com/doc/refman/8.4/en/privileges-provided.html)。当前验收不覆盖 TC/写入器凭据轮换、复制传播、外部秘密管理器、证书到期/吊销、长期负载或完整生产门禁。
