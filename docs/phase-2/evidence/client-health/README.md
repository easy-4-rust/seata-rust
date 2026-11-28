# 客户端 HTTP 健康探针验收

[运行契约](../../../phase-1/client-health-contract.md)；[原始证据包](20261128_health_release/)。

Rust 1.99.0 与 1.85.0 全工作区 `--all-features` 各 891 passed / 422 ignored；这不是忽略项通过。四项新增测试实际建立 TCP/HTTP，核验登记确认前后、资源新增导致旧登记失效、共享单向排空、拥有者关闭、监听关闭、认证先于路由、重复/错误/缺失凭据、无来源 503 及固定指标。没有把数据库健康等同于登记就绪。

两版本 observability 全功能及默认构建严格 Clippy 通过，默认回归通过。隔离副本仅将就绪判断中的登记合取移除，两版本同一 HTTP 测试均在首次 503 断言实际失败（0 passed / 1 failed）；不是编译失败。每个副本/工具链使用独立目标目录，生产源码未被变异。

`health_regression.py --output <新目录>` 可重新运行；包内 `commands.json`、stdout/stderr、隔离输入、源文件摘要、结束复核及 catalog 保留来源。未改写既有原 Java TC 现场证据；本增量没有运行新的 TC/MySQL 全局事务。RM host 进程接管、Undo 改写拒绝和恢复原字节继续完成，按[宿主契约](../../../phase-1/mysql-rm-host-contract.md)继续实施，WP07/生产门禁及 Phase 5–7 保持开放。
