# MySQL RM host

该工作区示例拥有真实 MySQL 资源管理器、专属持久日志、统一登记客户端及认证健康/指标监听器，接受原 TC 回调并复用原恢复引擎。没有业务 DML 入口。业务程序仍可通过 rbatis、SeaORM 或正式本地事务准备阶段一。

```powershell
cargo +1.85.0 build --locked -p seata-mysql-rm-host
# 从部署凭据渠道设置 SEATA_MYSQL_PASSWORD 与 SEATA_METRICS_TOKEN。
# 后者必须为 32–128 字节可见 ASCII；不要把凭据写入配置或命令参数。
& 'E:/seata/bin/seata-mysql-rm-host.exe' --client-config 'E:/seata/config/client.json' --host-config 'E:/seata/config/host.json'
```

客户端配置沿用 [SDK 示例](../../crates/seata_client/examples/client_config.json)，选择 `rm` 或 `tm_and_rm`；宿主配置见 [host_config.example.json](host_config.example.json)。示例中的文件、SAN、JDBC 配置、端口和用户须替换成部署实际值。两份配置职责独立，不进行搜索或隐式覆盖。`tc_tls` 必须与客户端的 `mutual_tls` 匹配；选择显式 plaintext 时省略该字段。

预先应用正式 MySQL 迁移、填写资源/JDBC 绑定并创建日志父目录。宿主不会建表、改绑定或创建目录。启动在有界事务中检查资源、TINYINT 和完整 JDBC 绑定并回滚；这不替代业务表准入。数据库默认验证 TLS 身份，`insecure_loopback` 仅是显式本机测试策略。

启动成功后 stdout 输出 schema 1 的 `started` NDJSON，含实际回环探针地址和 PID；正常停止后输出 `stopped`。失败仅在 stderr 输出静态阶段与独立清理标志。用法退出 64，静态配置退出 78，运行失败退出 1。路径参数保留操作系统路径，可含空格。不要根据进程已创建或 TCP 已连接判断登记成功。

同一 Bearer 令牌访问 `/metrics`、`/livez` 和 `/readyz`。就绪只证明启用角色原生登记且未排空，不证明数据库健康或事务终态。Ctrl-C 请求有序停止：先撤销就绪，再关闭客户端、监听器、数据库。受控父进程可显式传入 `--stdin-shutdown` 后发送 `shutdown\n`、CRLF 或关闭 stdin；其他行拒绝。默认不读取 stdin。业务 Pending 保留，停止不重发业务全局结束。

当前 Windows 双 Rust 与原 TC 运行证据按[宿主契约](../../docs/phase-1/mysql-rm-host-contract.md)验收，完成项以证据包为准。Unix SIGTERM 路径仅有条件实现，未据此声明 Linux 部署验证。生产权限、证书运维、持续负载及完整 WP07 仍需独立完成。
