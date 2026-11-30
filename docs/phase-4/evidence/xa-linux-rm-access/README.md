# XA 权限采样与同进程撤权恢复

规格事实源为 [权限健康契约](../../mysql-rm-host-xa-access-contract.md)、原 XA 分离授权契约及完整架构/V1 计划。合格现场为 [20261130_201246_fb555378](20261130_201246_fb555378/result.json)，属于选定范围的 V5_HOST 证据，不代表完整源码对等或生产门禁完成。

正式 `MySqlXaResourceManager::verify_rm_access(Duration)` 使用整体期限，在独占且退出即退休的连接上核对原绑定、五表/约束、直接全局 XA_RECOVER_ADMIN，并仅准备四条固定控制 DML。独立一般日志确认没有执行这些写语句、原生 XA 或 COMMIT。原 `verify_binding()` 语义保持；正常宿主只有显式设置 `xa_permissions` 时才启用权限启动检查及周期 readiness。见 [配置指南](../../../../examples/mysql_rm_host/README_XA_ACCESS.md)。

双 GNU Rust 1.99/1.85 每版实际执行两项组件测试：十三项权限逐一撤销后拒绝、恢复后通过，另验证无效期限、真实元数据锁等待下的取消与超时、连接回滚/退休及后续成功。共二十六项撤权检查、两次取消和两次超时；业务及协议行数保持零。旧生产实现反例 [RED](../xa-linux-access-probe-red/20261130_193156_7302d573/result.json) 在两版均因缺少 phase UPDATE 仍通过旧绑定检查而实际失败；RED 不计全局事务或成功证据。

原 Java TC、数据库 TLS、TC mTLS 下八笔提交/补偿事务完成。四个宿主强杀后接管用例，在原 Pending 上撤销替代宿主的 phase UPDATE：同一容器/PID readiness 从 200 变 503，TC 收到失败回调，控制状态仍为 phase=0/completed=0，业务未可见，原 Prepared 和 Pending 字节保留。恢复授权后同一进程恢复 200，原 TC 重试完成原 XID/branch，未重放业务或另起全局事务。

失败的 COM_STMT_PREPARE 在该固定 MySQL 版本中不提供 SQL_TEXT，也不写出成功 Prepare 日志。证据使用独立 TLS 会话的连接号/线程号，将服务器 1143、42000、零影响行及明确 phase 列 UPDATE 拒绝，与同一独占连接读取原 XID/branch 的 FOR UPDATE、TC 原帧失败响应、原物理状态对应。具体 UPDATE 调用位置由归档的 `MySqlXaBranchStore::bind` 源码对应，不将缺失 SQL_TEXT 伪造成实际捕获到的语句。原始错误观察与一般日志均保留。

独立复验：

```powershell
python -B tools/formal-source-junit/validate_linux_xa_access.py docs/phase-4/evidence/xa-linux-rm-access/20261130_201246_fb555378
python -B tools/formal-source-junit/validate_xa_grant_probe_queries.py docs/phase-4/evidence/xa-linux-rm-access/20261130_201246_fb555378
```

此前三个失败现场完整保留：195321 的锁持有者/观察者共用连接触发 1100；195710 和 200252 的观察条件误要求失败 Prepare 提供 SQL_TEXT。200751 实际完成八笔事务，但二进制 SQL 字段的 JSON Base64 表达使独立验证器拒绝，亦不计入合格现场。最终现场通过显式字符转换重新完整运行，没有改写旧现场来取得通过。

本机双 Rust 的数据库单元测试各 68 项、宿主 XA 测试各 19 项、默认配置测试各 7 项通过；数据库/宿主 XA 严格 all-target Clippy 及 GNU 构建检查通过。这些是受影响范围的检查，宿主测试包含重复执行的单元测试，不合计成独立测试总数。完整工作区和 Windows 实际事务本轮未重跑。无新增依赖；直接授权 profile 不展开角色，权限采样不保证随后执行仍有权限。完整 Phase 4/WP05/WP07、原 TC 数据库故障门禁及 Phase 5–7 保持开放。

十五项新增权限证据削弱及九十五项既有授权/TLS/宿主/原始证据/绑定退休削弱全部拒绝，修改前后正向现场仍通过。报告和实际检查日志见 [补充验证记录](verification-20261130/catalog.json)，机器汇总见 [access.json](../../mysql-rm-host-xa-access.json)。补充脚本、文档和报告不冒充原运行前已冻结的输入。

RED、三个失败现场、一个验证器拒绝现场及最终合格现场共 188 个自有容器均已移除，docker ps -a 按各自 owner 复查为零；合格现场为 56 个。195710/200252 的原失败 catalog 在 finally 中生成后才产生 `proxy-cleanup-failure.json`，存在这一成员覆盖缺口；原 catalog 未重写，补充清理报告单独记录该文件摘要，两个现场仍为不合格。最终合格现场 catalog 成员和摘要完整，独立环境/清理校验通过。
