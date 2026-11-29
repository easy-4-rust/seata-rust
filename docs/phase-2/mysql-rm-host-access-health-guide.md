# 宿主显式权限健康配置

规格事实源：[显式权限健康契约](../phase-1/mysql-rm-host-access-health-contract.md)。适用于现有正常功能宿主，不启用业务阶段一提交功能。

在原 schema 1 宿主 JSON 中增加：

```json
{
  "at_permissions": {
    "business_tables": ["orders", "order_items"],
    "check_timeout_ms": 2000
  }
}
```

上面是新增字段片段，需合并到已有的完整 database、journal、metrics 等配置中。清单必须包含本宿主负责的业务表，1–64 张、同一个 schema，不支持限定名、重复名、Undo 或内部控制表。检查期限为 100–30000ms。未设置或设为 null 时维持既有资源/JDBC 绑定采样，不会自动发现业务表或证明业务权限齐全。

采样采用原 MySQL 的权限检查：核对物理实例、完整 JDBC 绑定、Undo/恢复表、业务表元数据与当前触发器/外键约束，然后只准备固定 DML，不执行准备好的 DML。独占租约每次关闭，不复用旧准备结果；采样失败、超时或过期使认证后的 `/readyz` 返回 503，成功返回 200。`/livez` 和认证策略保持原语义。授权恢复后，同一宿主可自行重新就绪。

这不会为宿主执行 GRANT、创建业务表、写入 Undo 或修复绑定。部署者应先应用[分离账号授权模板](../../deploy/mysql/README.md)，业务清单也由部署者维护。健康结果是一次采样，后续真实事务仍须执行原来的权限、元数据、锁、Undo SHA 与终态检查。

核心只准备协议、五类撤权、64 表、真实 MDL 等待取消/超时及数据/自增序列不变已通过[双版本原包现场](evidence/mysql-at-access-prepare/README.md)。[正常宿主现场](evidence/mysql-rm-host-access-health/README.md)另通过双版本四笔原 Java TC 恢复、28 项 HTTP 故障检查、两个隔离生产代码反例，以及各 916 passed / 429 ignored 的工作区回归和严格检查。完整 V1/生产门禁保持开放。
