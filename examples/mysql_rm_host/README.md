# MySQL RM host

该工作区示例拥有真实 MySQL 资源管理器、专属持久日志、统一登记客户端及认证健康/指标监听器，接受原 TC 回调并复用原恢复引擎。没有业务 DML 入口。业务程序仍可通过 rbatis、SeaORM 或正式本地事务准备阶段一。

```powershell
cargo +1.85.0 build --locked -p seata-mysql-rm-host
# 从部署凭据渠道设置 SEATA_MYSQL_PASSWORD 与 SEATA_METRICS_TOKEN。
# 后者必须为 32–128 字节可见 ASCII；不要把凭据写入配置或命令参数。
& 'E:/seata/bin/seata-mysql-rm-host.exe' --client-config 'E:/seata/config/client.json' --host-config 'E:/seata/config/host.json'
```

部署前可在同一命令后加 `--check-config`：复用正常配置加载器，静态检查成功后退出 0，并仅输出 `configuration_validated`（`static_only: true`）事件。此模式不连接 MySQL/TC、不占用探针端口、不打开或修改分支/进程日志；不能与 `--stdin-shutdown` 合用。它不证明远端权限、证书握手、日志可写性或运行就绪，仍须执行正常启动及健康验收。配置和环境凭据错误继续退出 78。

客户端配置沿用 [SDK 示例](../../crates/seata_client/examples/client_config.json)，选择 `rm` 或 `tm_and_rm`；宿主配置见 [host_config.example.json](host_config.example.json)。示例中的文件、SAN、JDBC 配置、端口、用户及业务表清单须替换成部署实际值。两份配置职责独立，不进行搜索或隐式覆盖。`tc_tls` 必须与客户端的 `mutual_tls` 匹配；选择显式 plaintext 时省略该字段。

预先应用正式 MySQL 迁移、填写资源/JDBC 绑定、创建真实业务表及日志父目录，按[分离账号授权模板](../../deploy/mysql/README.md)配置账号。宿主不会建表、改绑定或创建分支日志的父目录。启动在有界事务中检查资源、TINYINT 和完整 JDBC 绑定并回滚；后续周期检查仍在原数据源上采样。

数据库默认验证 TLS 身份，示例中的 `database.host` 必须与 MySQL 服务端证书的 SAN 匹配。使用 `REQUIRE X509` 账号时，除 CA 外，还必须成对提供 `client_certificate_pem` 和 `client_private_key_pem`；它们是数据库客户端的 PEM 身份，与 `tc_tls` 的 DER 身份分别配置，不能互相替代。证书路径指向部署凭据渠道提供的文件，配置中不填写密钥内容或口令。`insecure_loopback` 仅是显式本机测试策略。

示例显式启用 `at_permissions`，须把 `orders`、`order_items` 替换为本宿主实际负责的全部业务表，并逐表应用权限模板。该清单为 1–64 张同 schema 表；采样核对绑定、Undo/恢复表、业务元数据和约束，只准备固定 DML，不执行这些 DML。缺表、撤权、超时或采样过期使就绪失败；恢复后同一宿主可重新就绪。省略此字段或设为 null 时只保留绑定检查，不自动发现业务表。详见[权限健康指南](../../docs/phase-2/mysql-rm-host-access-health-guide.md)。

启动成功后 stdout 输出 schema 1 的 `started` NDJSON，含实际回环探针地址和 PID；正常停止后输出 `stopped`。失败仅在 stderr 输出静态阶段与独立清理标志。用法退出 64，静态配置退出 78，运行失败退出 1。路径参数保留操作系统路径，可含空格。不要根据进程已创建或 TCP 已连接判断登记成功。

同一 Bearer 令牌访问 `/metrics`、`/livez` 和 `/readyz`。就绪要求启用角色原生登记、未排空及数据库采样有效；显式配置 `at_permissions` 时还要求该权限采样成功。它是有时效的健康结果，不代表所有写入器已受控或任何事务已完成。`/livez` 不因数据库采样失败而自动失败。

Windows Ctrl-C/Ctrl-Break 与 Unix SIGINT/SIGTERM 请求有序停止：先撤销就绪，再关闭客户端、监听器、数据库。ProcessControl 在启用 signal 驱动的 Tokio 运行时中构造，返回前安装接收器，保留首次等待前到达的事件；取消等待后仍可复用。参见[双版本真实 OS 验证](../../docs/phase-2/evidence/host-windows-signals/README.md)。它不接管 Windows 服务控制管理器或注销/系统关机事件。

受控父进程可显式传入 `--stdin-shutdown` 后发送 `shutdown\n`、CRLF 或关闭 stdin；其他行拒绝。默认不读取 stdin。业务 Pending 保留，停止不重发业务全局结束。需要结构化日志及显式轮转时按[日志轮转指南](../../docs/phase-2/mysql-rm-host-log-rotation-guide.md)配置，轮转目录与分支日志分别管理。

Windows 双 Rust 与原 TC 运行证据按[宿主契约](../../docs/phase-1/mysql-rm-host-contract.md)验收。Linux 已有[原 TC 强杀/重启](../../docs/phase-2/evidence/linux-rm-host-recovery/README.md)、[数据库 TLS](../../docs/phase-2/evidence/linux-rm-host-database-tls/README.md)、[分离授权及撤权恢复](../../docs/phase-2/evidence/linux-rm-host-privileges/README.md)和[日志轮转](../../docs/phase-2/evidence/linux-host-log-rotation/README.md)的选定现场；各包的平台、工具链和范围以原记录为准。这些不替代完整生产部署、全部写入器封闭、证书生命周期、长期负载及 WP07 总验收。

## 显式嵌入 TCC 业务动作

启用 `tcc` feature 后，应用可通过 `HostConfig::load_tcc`、`HostTccAction` 和 `MySqlRmHost::start_tcc` 绑定真实业务实现。默认命令行和 `HostConfig::load` 会拒绝 TCC 配置；TCC 需要应用提供动作对象，不能仅凭 JSON 启动。程序化入口沿用正常宿主的登记、分支日志、关闭控制与认证探针。

配置设置 `transaction_mode: "tcc"`，省略 `database.jdbc_profile`、`at_permissions` 和 `xa_permissions`，数据库连接池至少两个槽。提前部署 019 Fence；任一动作启用 `with_context_reporting()` 时，还须部署 020 上下文表。宿主只核对结构，不创建或自动迁移表，也不调用 Try 检查业务权限。

下面的 `static_action` 和 `reporting_action` 是应用已实现的真实 `Arc<dyn TccBusinessAction>`，`args` 来自正常显式配置参数：

```rust
let config = HostConfig::load_tcc(&args)?;
let actions = vec![
    HostTccAction::new("reserve_order".into(), static_action)?,
    HostTccAction::new("reserve_inventory".into(), reporting_action)?
        .with_context_reporting(),
];
let host = MySqlRmHost::start_tcc(config, actions).await?;
// 应用等待其正常停止事件后，完成资源关闭。
host.shutdown().await?;
```

动作集合为 1–16 个，名字按 UTF-8 字节计最多 512；精确名称不得为空、重复或包含广告分隔符逗号。每个动作的 Try/Confirm/Cancel 使用传入的 `TccTransaction` 执行业务 DML，不自行打开连接或提交事务。静态与上下文报告模式、动作名、实现语义、数据库和日志归属须与原登记保持一致；不得清空终态 Fence 以允许迟到 Try。

周期 readiness 同样核对 019/必要的 020；结构损坏或检查超时会失去就绪，恢复后可重新就绪。TCC 不输出 AT 专用 Undo/阶段一指标。见 [TCC 宿主契约](../../docs/phase-4/mysql-rm-host-tcc-contract.md)、[部署检查证据](../../docs/phase-4/evidence/mysql-rm-host-tcc-binding/README.md)和[原 TC 运行证据](../../docs/phase-4/evidence/mysql-rm-host-tcc-runtime/README.md)。Linux 及完整生产门禁仍待验证。
