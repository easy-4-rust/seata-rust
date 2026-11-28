# 配置入口与原生登记就绪

权威现场：[20261128_222428_1dd1e5da](20261128_222428_1dd1e5da/result.json)，对应[配置契约](../../../phase-1/client-configuration-contract.md)及原 WP07。

正式 `seata-client` 的可选 `config` 功能解析最多 64 KiB 的 schema_version=1 JSON，严格拒绝未知/重复字段、类型错误、非法预算与尾随文档。凭据、TLS 材料、RM 目录/日志、停止证明信任域由应用注入，模式/角色不匹配在网络启动之前失败；SDK 不读取环境、文件或 DNS。默认 Debug/Display 不回显身份/凭据/原文，JSON 结构错误保留安全行列。

`ClientConfig::builder().start()` 等待每个启用角色原生登记 ready，不能以 TCP/TLS 成功冒充登记。原手工 `build` 语义保持不变。新增只读 readiness 采样与有界等待，复用原池的代际/资源修订核验；动态资源变更立即使旧登记失效。观察取消不关闭拥有者；配置启动取消/超时清理后 Pending 日志可重新打开，且同时保留等待与关闭错误。采样不授予请求/恢复权限，不证明数据库或业务健康。

双 Rust 1.99/1.85 的真实原 Java TC/MySQL 各运行三项 rbatis 原生 CRUD 的提交与补偿，共 **12 笔全局事务**；四组启动返回均记录 TM/RM ready=1，且最终两方关闭。原 Java Undo parser、原子 SHA-256、业务原值、锁和回调均独立核验。

双版本全工作区各 **887 passed / 422 ignored**；客户端严格 all-target/all-feature Clippy、默认功能 10 项、仅 JSON/无 TLS 功能 17 项及其严格 Clippy 均通过。正常依赖图默认没有 JSON，启用配置后也没有数据库/ORM/time 依赖。

初始 API 缺失编译证据单独标为 `api-absence`，不冒充功能性 RED。另在 D 盘独立源码/目标目录中只移除根文档的 deny_unknown_fields，两个版本均实际执行到“未知字段被接受”的目标测试失败；完整源码、精确变更、锁与日志被保存。正式源码没有随反例变化。

冻结源码起止摘要一致。最终 1868 个成员的 catalog SHA-256 为 `22ff0e93217f7d86b60e9cd39129ba739a8b0a1180b52f6918fd4c30b9a9119a`。

复验：`python -B tools/formal-source-junit/configuration_regression.py docs/phase-2/evidence/client-configuration/20261128_222428_1dd1e5da --verify-only`。原生重跑使用 `native_config_mysql.py`，之后运行 `configuration_regression.py <packet>`。

配置热加载、发现/集群、HTTP 业务健康路由、实际部署/证书运维/长时负载、完整 SQL/全部写入器、生产总 Gate 以及后续 Phase 5–7 仍未完成。新入口不自动推进业务二阶段，不改变实验性 changed COMMIT 的开关。
