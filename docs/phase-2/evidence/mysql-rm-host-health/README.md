# 宿主数据库就绪门禁

[正式契约](../../../phase-1/mysql-rm-host-database-health-contract.md)；[通过现场](20261129_214702_e332d660/result.json)；[实施前真实 RED](20261129_214032_250a4339/1.99/database_health/binding-failed-failed.json)。

正常宿主现在将原 TC 登记、单向排空标志与有期限数据库绑定采样组合。后台每次检查最多 2 秒，完成后间隔 1 秒；成功有效 3 秒。HTTP 只读状态，未采样、失败或过期都返回 503；live、认证和固定指标保持原语义。既有库默认 ReadinessMonitor 不自动增加外部依赖，新 with_dependency 显式组合；依赖关闭后不能被迟到成功重新开放。

实施前 Rust 1.99 的真实宿主在 JDBC 绑定已改成错误配置后仍持续返回 200，原始采样、旧核心源码与基线提交均保留，不把这轮失败算作通过。实施后双 Rust 共 20 个正常宿主进程场景通过，包含每版同一 PID 下绑定错误/恢复、撤销 SELECT/补授权、真实 MySQL 停止/重启。故障期 ready 为 503、live 为 200，恢复后回到 200，认证保持有效；SQL 独立证明配置/授权改变和恢复、Docker 实际停止及同一物理 UUID，原 TC 每宿主仅一次 RM 登记，零业务事务。

观察任务在首个有界采样完成后启动；正常关闭、直接 Drop 及指标启动失败均撤销依赖并取消任务。单元测试确认任务捕获的资源已释放，成功状态不可重新发布；真实 HTTP 测试确认依赖组合、过期、恢复与 close 不可逆。过期单元检查及锁损坏失败关闭亦通过。检查复用原 verify_at_binding，不增加业务重试或控制写入。

当前源码还重跑 [数据库 TLS 接管](../mysql-rm-host-database-tls/20261129_214723_d76b6ef4/result.json)：双版本四笔原 TC 提交/补偿与十项真实身份拒绝通过。新后台观察存在时，X509/TLS 1.3 下首宿主 Pending 死亡、第二宿主拒绝 Undo 改写、恢复原字节后同 PID/分支完成；原 Java parser、帧、锁、摘要及持久日志独立核验。公开 PEM 与证据 DER 一致，私钥仅 D 盘。

双版本工作区各 911 passed / 425 ignored；host 与 observability 严格 Clippy、默认 observability 构建、格式检查通过，正常宿主依赖图无 experimental_changed_commit。隔离副本只移除依赖门禁，两版本原六项 HTTP 测试均实际变为 4 passed / 2 failed，生产源码没有变更。

复验 `validate_rm_host.py --evidence <通过包>` 与 `validate_rm_host_recovery.py --evidence <TLS 包>`；现场重跑 `native_rm_host.py --database-health`，TLS 重跑 `native_rm_host_recovery.py --database-tls`；完整回归 `rm_host_health_regression.py --evidence <通过包> --database-tls <TLS 包>`。历史包使用对应提交源码。

该就绪门禁不证明所有业务表、DML/Undo 权限或全部 Pending 已完成。生产最小权限、长时负载、证书生命周期、Linux、完整 SQL/写入器和 Phase 5–7 继续开放。
