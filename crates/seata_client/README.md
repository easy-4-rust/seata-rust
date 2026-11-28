# seata-client

统一拥有 TM/RM 的配置和生命周期。通过 `SeataClient::builder(connection, identity)` 提供同一连接配置与登记身份，再显式调用 `enable_tm()`、`enable_rm(catalog, store)`，以及 `allow_plaintext()` 或启用 `tls` 功能后的 `transport_tls(tls)`。

`build().await` 建立本地拥有者，TC 登记成功仍须查看原管理器连接状态。`transaction_manager()` 和 `resource_manager()` 返回借用；事务、分支、资源目录、恢复权限及只读采样器沿用底层公开 API。AT/XA/TCC 引擎由原 `BranchResource` 接入，正常依赖图不引入数据库或 ORM。

RM 先启动；TM 启动失败时等待 RM 清理。`shutdown().await` 消费入口，依次尝试两方关闭并保留独立错误。丢弃或取消关闭使用底层拥有者 Drop；Pending 日志保留，关闭不会替业务发送 Commit/Rollback。

默认没有传输策略，必须显式选择。两个角色共用 TLS 身份、信任和登记预算，没有单独覆盖或明文回退。错误的 Debug/Display 只输出固定诊断，原错误仅经显式访问器取得。

验收见 [统一入口契约](../../docs/phase-1/client-facade-contract.md)。实际 TCP/mTLS、独占日志和原 Java TC 联试分开记录；该入口的交付不代表 WP07 全部完成。

启用 `config` 后，`ClientConfig::from_json(&bytes)` 接受最多 64 KiB 的 schema_version=1 文档，拒绝未知/重复字段及非法预算；[完整文档示例](examples/client_config.json)明确使用 mutual_tls，需要同时启用 `tls`。JSON 不包含凭据、证书、私钥、日志路径或恢复权限，SDK 不读取文件、环境变量或 DNS。错误保留固定分类与 JSON 行列，不回显原文。

应用可用 `tm_enabled()`、`rm_enabled()`、`requires_tls()` 从已校验配置选择资产，无需重新读取原 JSON。以下示例对应双角色 mTLS 文档；应用先取得目录、专属日志、登记凭据与已验证 TLS 配置，再使用：

```rust,ignore
let client = ClientConfig::from_json(&bytes)?
    .builder()
    .resources(catalog, branch_store)
    .registration_extra_data(credential)
    .transport_tls(tls)
    .start()
    .await?;
```

`start()` 与手工入口 `build()` 不同：它在有限启动预算内等待所有启用角色的原生登记就绪；超时后关闭客户端并分别保留就绪与清理错误。启动/关闭被取消仍保留 Pending 日志；不产生恢复控制权限，不替代原 TC 回调或业务事务结果。

`readiness_sampler().snapshot()` 和 `readiness()` 仅返回角色就绪计数及关闭状态，RM 资源修订变化会使旧登记立即失效。`wait_ready(timeout)` 需要启用时间的 Tokio 运行时，取消观察不关闭拥有者。这些采样不授予请求能力，也不代表数据库或业务健康。详见[配置契约](../../docs/phase-1/client-configuration-contract.md)。
