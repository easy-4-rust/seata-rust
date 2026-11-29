# MySQL AT 分离部署授权

按 [正式权限契约](../../docs/phase-1/mysql-rm-host-privileges-contract.md)部署；验收结果以对应证据包为准。本目录是显式 SQL 模板，不是宿主自动迁移器。

部署管理员先应用原 Java Undo 及已选 AT 迁移，创建实际业务表和唯一资源/JDBC 绑定。通过凭据渠道创建 REQUIRE X509 的运行账号及 ACCOUNT LOCK 的元数据账号，不在仓库、命令行或模板中填写口令。以该锁定账号作为显式 DEFINER 安装 `crates/seata_db_mysql/migrations/012_seata_rs_at_constraint_flags.sql` 的原过程体；部署管理员负责 DEFINER 及对象授权。

审核并替换模板中的 SCHEMA、BUSINESS_TABLE、WRITER_USER、RM_USER、METADATA_USER、ACCOUNT_HOST。值必须是已经确认的真实对象和部署账号，不能来自应用请求；不要把未审查字符串交给文本替换。生产 ACCOUNT_HOST 使用部署网络边界，测试夹具的 `%` 不构成生产建议。

先执行元数据定义者模板，再按每个实际业务表执行写入器/独立宿主模板；对多个表重复 GRANT 不扩大到 schema 级 DML。写入器的 schema 级 CREATE TEMPORARY TABLES 用于显式 INSERT 主键的真实类型赋值，不授予永久 CREATE/ALTER/DROP。独立宿主没有该权限或提交尝试表权限。绑定只读；Undo 无 UPDATE；历史无 DELETE；宿主不能 UPDATE 原摘要和阶段一见证。账号应从无额外权限的预置身份开始，GRANT 模板不会替你删除旧权限、角色或全局授权；必须独立核对完整 SHOW GRANTS 及实际拒绝行为。

切换已有部署须先停写、排空在途 XID、保存绑定/历史及回滚点，再切换运行身份。恢复旧身份也必须沿同样边界操作；不要删除 Undo、分支历史或重新执行业务。宿主 readiness 检查数据库绑定，不能代替具体业务表/Undo/控制列权限验证。权限故障保留 Pending，通过 TC 重试及原分支恢复，不重新发起原业务。

这些权限不能阻止持有业务 DML 凭据的外部程序绕过 AT。数据库凭据、宿主进程与业务入口仍须受部署控制；完整写入器封闭、证书轮换、生产负载和平台运行验收保持开放。
