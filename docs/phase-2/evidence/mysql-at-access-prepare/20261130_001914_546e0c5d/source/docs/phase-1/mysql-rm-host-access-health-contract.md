# 宿主显式业务权限与 AT 准入就绪采样

事实源：WP07、宿主数据库健康与分离授权契约。默认未声明业务清单时保留原绑定采样语义；本项扩展显式选择的部署，不关闭完整生产或 Phase 5–7。

1. 宿主 schema 1 增加可选 `at_permissions` 对象，含 `business_tables` 和 `check_timeout_ms`。清单必须为 1–64 个同 schema 的现有 AT 标识符，拒绝大小写重复、Undo/内部 `seata_rs_` 对象和不合法标识；超时 100–30000ms。全部静态验证在网络/日志副作用前完成，错误仅输出固定阶段。缺省/空值沿既有绑定健康，不接受空清单假装启用。
2. 正式数据源提供只读能力 `verify_at_rm_access(profile, plan)`。在一次绝对操作期限内，获取原池独占租约、先设置 close_on_drop，再清除旧 prepared statement 缓存、核对原物理实例/schema、资源及完整 JDBC 绑定，验证原 Undo/恢复表与每张业务表的正式元数据/当前约束。仅接受当前 SHA 恢复表及可由既有 AT 执行器处理的表，采样不代替后续事务的实际准入或锁覆盖。
3. 权限由原 MySQL 实际准备而非执行 DML 验证。控制表检查 Normal Undo SELECT/INSERT/DELETE、恢复表 SELECT/INSERT 和宿主阶段/终态 UPDATE 列；不要求宿主修改摘要/见证、访问阶段一尝试表或创建临时表。业务表检查完整行 SELECT/INSERT/DELETE 及非主键 UPDATE；只有主键的表没有业务 UPDATE 要求。固定 SQL 由已验证元数据生成，不接受原 SQL、表达式、UDF 或业务参数。
4. `COM_STMT_PREPARE` 只做权限/结构准备；不发送对应业务 `COM_STMT_EXECUTE`。元数据、绑定查询及 ROLLBACK 可以实际执行，不写业务/Undo/控制记录，不登记分支，不分配业务自增键。成功与错误均在原事务回滚，超时/取消关闭实际租约，旧准备语句不跨次复用。保留原错误分类与脱敏，不向 HTTP 暴露表、SQL、凭据或驱动原文。
5. 后台串行采样，完成后间隔 1 秒。启用权限清单时一次采样受配置期限及原数据源操作期限共同限制，成功有效期为配置期限加 1 秒；未声明时仍为 2 秒检查/3 秒有效期。初始、失败、过期或任务结束均未就绪；HTTP 只读取采样状态，认证、live、排空优先、取消并等待任务的生命周期保持。
6. 新配置第一次成功绑定后可以启动为未就绪，后续权限恢复可在同 PID 变为 ready；明显无效清单静态拒绝。真实 X509 MySQL 与原 Java TC 下，依次撤销业务列 UPDATE、Undo DELETE、恢复终态列 UPDATE、元数据过程 EXECUTE，并恢复原权限。就绪必须 503→200，live/认证不变、同 PID 不重复原业务。选择性 DDL/约束改变亦须拒绝或在预算内退出，原 Pending 保留。
7. 双 Rust 1.99/1.85 使用分离部署账号执行原 TC 四笔提交/补偿：次宿主拒绝改写 Undo，恢复字节但缺少 Undo DELETE 时实际回调 1142 且 readiness=503，恢复权限后同 PID、同分支完成并回到 200。原 Java parser、SQL、SHA/锁/终态和 TCP 进程/代际证明保留。另以独立真实 MySQL 和原包观测验证仅准备的权限检查、缓存撤权、数据/序列不变、取消/MDL 释放和清单边界；移除生产权限门禁的隔离副本必须在真实 HTTP 夹具中失败。
8. 清单的完整性由部署者负责；未声明表、之后的新 SQL、运行时 TOCTOU、外部绕过 AT 的写入器与生产容量不能由健康采样证明。固定服务器以外版本、Linux、证书生命周期、完整写入器封闭及完整 WP05/WP07 保持开放。授权模板仍由部署者显式应用，宿主不会 GRANT、建表或修复绑定。

机制依据与版本边界：[MySQL 8.4.13 prepared statements 源码](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.4.13/sql/sql_prepare.cc)、[INSERT 权限前检源码](https://raw.githubusercontent.com/mysql/mysql-server/mysql-8.4.13/sql/sql_insert.cc)、[授权变更生效规则](https://dev.mysql.com/doc/refman/8.4/en/privilege-changes.html)。源码分析由真实服务器准备/拒绝及原包观测补证，不单独作为完成证明。
