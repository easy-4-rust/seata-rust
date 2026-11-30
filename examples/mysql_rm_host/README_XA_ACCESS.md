# XA 权限健康采样

本配置扩展 [XA 宿主](README_XA.md)。在现有 XA 的 host 配置中增加：

```json
{
  "transaction_mode": "xa",
  "xa_permissions": {
    "check_timeout_ms": 2000
  }
}
```

这是配置片段，数据库、日志及客户端等其他必填配置继续沿用完整 XA 示例。省略 `xa_permissions` 时保持原有绑定健康检查。AT 模式不能设置此字段。超时范围为 100–30000 毫秒，非法值在数据库连接和 TC 登记前拒绝。

启用后，启动在 TC 登记前执行权限采样；运行期间每秒重新采样。采样失败使 `/readyz` 返回 503；权限恢复并重新采样成功后恢复 200。采样不创建业务分支，也不决定已有分支的提交或回滚方向。

采样核对物理数据库绑定、五张 XA 协议表及约束、直接全局 `XA_RECOVER_ADMIN`，并仅准备固定控制表 INSERT/UPDATE。不会执行这些写语句，不会发送原生 XA、COMMIT 或 GRANT。整体超时包含连接获取、语句缓存清理、元数据、权限、语句准备和回滚；出错或取消后的连接退休。

权限采样是一个时间点的观察。准备语句成功不能保证随后执行仍成功，也不能代替真实回调的错误处理。当前支持显式直接授权 profile，不展开角色授权；使用 [分离授权模板](../../deploy/mysql/README_XA.md)，并保留其中对 `LOCK TABLES` 和全局 `XA_RECOVER_ADMIN` 的权限边界说明。

公共 API 为 `MySqlXaResourceManager::verify_rm_access(Duration)`，仅在 `xa` feature 下提供。原有 `verify_binding()` 的行为保持不变。

验收定义见 [权限健康与撤权恢复契约](../../docs/phase-4/mysql-rm-host-xa-access-contract.md)。该可选能力不代表完整生产门禁或全计划已完成。
