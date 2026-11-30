# XA 写入器与宿主分离授权

对应 [Phase 4 权限契约](../../docs/phase-4/mysql-rm-host-xa-privileges-contract.md)。管理员先安装 014–018 五张 XA 协议表和实际业务表，再创建 REQUIRE X509 的写入器/RM 账号。以 ACCOUNT LOCK 的专用定义者安装 012 元数据过程原体，并使用既有 `at_metadata_grants.sql.in` 授权该定义者；过程名称的 AT 前缀保留，不表示 XA 需要 Undo 或 AT 绑定表。

审查并替换 SCHEMA、BUSINESS_TABLE、WRITER_USER、RM_USER、METADATA_USER、ACCOUNT_HOST。值仅能来自部署对象清单，不能来自应用请求。模板没有口令、CREATE USER 或自动撤权；应从无额外权限/角色的预置身份开始，独立检查完整 SHOW GRANTS 和实际拒绝。测试的 `%` 不是生产网络配置建议。

`xa_writer_grants.sql.in` 仅负责第一阶段 CRUD、登记和 Prepare，不能处理正式二阶段回调。每个实际业务表单独授权，不扩展 schema DML。`xa_rm_grants.sql.in` 用于独立正常宿主：没有业务表权限，没有原见证/Prepare/登记 INSERT，没有协议身份 UPDATE 或历史 DELETE；只允许实际恢复所需的窄控制列更新和原 guard 插入。同进程写入器/RM 必须显式审查两套权限的合并，不能直接套用分离 profile。

既有协议门闩使用 SELECT FOR UPDATE，按 [MySQL 锁读权限](https://dev.mysql.com/doc/refman/8.0/en/innodb-locking-reads.html)需要 SELECT 及 UPDATE/DELETE/LOCK TABLES 之一。两个模板选择所选 schema 的 LOCK TABLES，保留原锁语义且不授予额外协议列 UPDATE/DELETE。[该权限](https://dev.mysql.com/doc/refman/8.4/en/privileges-provided.html)可以锁定当前账号有 SELECT 的表，包括阻塞其他会话的写锁；它不是数据写权限，但属于可用性信任边界。没有 SELECT 的其他表不因该授权获得锁定能力，必须通过实际拒绝验证；不可把该 profile 称为无显式锁权限。

宿主模板包含全局 XA_RECOVER_ADMIN，作用域不是业务 schema。MySQL 的 [XA RECOVER 文档](https://dev.mysql.com/doc/refman/8.4/en/xa-statements.html)说明其列举服务端 Prepared 事务，不按发起客户端过滤；因此宿主运行凭据属于 XA 恢复管理信任域，模板不提供跨租户 Prepared 隔离保证。原业务身份/方向检查约束 SDK 正式入口，不能代替对数据库管理员凭据的管理。

切换已有部署前排空在途事务，保存分支历史、实例/schema 身份和原日志，并保留回滚点。不能通过删历史或重新执行业务完成切换。授权故障须保留原 Pending，经原 TC 回调重试；绑定 readiness 不验证所有业务 DML 或 XA 恢复管理权限。完整生产上线、全部 XA 状态及长期负载仍需独立验收。
