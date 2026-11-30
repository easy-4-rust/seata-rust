# XA 宿主显式权限健康检查与撤权恢复

延续 XA 分离授权契约。本增量新增可选能力，不改变旧绑定检查、默认 AT 或省略配置时的健康语义。

1. 新增 MySqlXaResourceManager 的有界权限检查 API，在当前物理身份/五表/约束验证后，以全新独占租约仅 COM_STMT_PREPARE 固定宿主控制 DML，检查直接全局 XA_RECOVER_ADMIN；不发布 Statement，不执行这些 DML、不发送原生 XA、COMMIT 或授权。
2. 整体期限覆盖取连接、清缓存、元数据、授权、准备和回滚；错误/取消退休原连接。任何准备成功只代表本次权限采样，不授予结束方向或全局完成推断。
3. 正常宿主可显式配置 xa_permissions.check_timeout_ms，范围 100..30000；仅 XA 模式允许，静态错误零 I/O。启动在 TC 登记前检查，周期 readiness 使用相同权限采样；默认继续原 binding。
4. 双 Rust 真实数据库覆盖宿主原分支 INSERT、phase/completed UPDATE、guard INSERT、Prepare phase UPDATE、五表读取/元数据及 XA_RECOVER_ADMIN 撤权后拒绝、恢复后通过。独立一般日志证明控制 DML 仅 Prepare、无 Execute/Query 写入，协议行数和业务不变。
5. 原 TC、双 TLS、原 Pending 强杀接管时撤销新宿主控制列权限：同 PID readiness 503，真实回调 UPDATE 被拒绝、原 Prepared/业务/原方向与 Pending 保持；重新授权后 readiness 200，原 TC 重试完成同一分支。不通过重放业务或新 Begin 恢复。

检查按显式直接授权 profile 采样，不自动展开角色；不包含业务 DML 权限、证书生命周期、所有 XA 状态或全部生产门禁。原 TC 数据库故障、完整 Phase 4/WP07 及后续全计划保持开放。
