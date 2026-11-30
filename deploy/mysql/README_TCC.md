# TCC 写入器与正常宿主的分离授权

对应 [Phase4 安全合同](../../docs/phase-4/mysql-rm-host-tcc-security-contract.md)。本模板覆盖已安装 019 Fence、020 动态上下文表的 TCC 部署。管理员先安装业务表和原体 012 元数据过程；过程由 ACCOUNT LOCK 的专用账号定义，使用既有 at_metadata_grants.sql.in 授予定义者 TRIGGER/REFERENCES/EXECUTE。AT 名称前缀不表示需要 Undo 或 AT 绑定表。

| 能力 | Try 写入器 | Confirm/Cancel 宿主 |
|---|---|---|
| 明确列出的业务表 | CRUD | CRUD |
| Fence | SELECT/INSERT | SELECT/INSERT/UPDATE(status) |
| 上下文历史 | SELECT/INSERT | SELECT |
| Fence 身份、原参数或历史删除 | 拒绝 | 拒绝 |
| 元数据约束过程 | EXECUTE | EXECUTE |
| 其他表、DDL、系统管理 | 不授权 | 不授权 |

TCC Confirm/Cancel 会执行业务 SQL，和没有业务权限的 XA 宿主不同。每个业务表单独渲染授权，使用无额外权限/默认角色的预置身份，核对完整 SHOW GRANTS 与真实拒绝结果。模板不包含口令或自动撤权逻辑。变量 SCHEMA、BUSINESS_TABLE、WRITER_USER、RM_USER、ACCOUNT_HOST 来自部署对象清单；测试的 `%` 不是生产网络配置建议。

现有门闩使用 SELECT FOR UPDATE，按 [MySQL 8.4 锁读权限](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html)需要 SELECT 及 UPDATE/DELETE/LOCK TABLES 中至少一项。模板保留目标 schema 的 LOCK TABLES；[该权限](https://dev.mysql.com/doc/refman/8.4/en/privileges-provided.html)也允许锁定有 SELECT 的表，属于可用性信任边界。它不会为没有 SELECT 的其他表增加数据访问能力，须实际验证拒绝。

运行账号使用独立口令与 REQUIRE X509，正常宿主启用 VerifyIdentity、可信 CA 及客户端身份。业务进程只挂载客户端证书材料，服务端私钥由数据库进程持有。测试记录实际 SQL 会话账号、TLS1.3 和密码套件，并实测恢复口令不能登录写入器；公开证据脱敏。测试客户端证书复用不代表按证书主题做角色授权。

此 profile 用于已安排回调所有权交接的分离部署。Try 身份不具备正式二阶段更新能力；同进程处理 Try 和回调需要独立审查权限合并、TC 路由、关闭及原日志策略。切换账号前保留原日志、实例/schema、动作名和 context_reporting 语义，排空或明确交接在途事务。保留终态 Fence 与版本历史，恢复沿原 TC 的同分支重试完成。

生产者夹具有管理员观察连接用于建表和验收查询，实际 Try 业务连接使用窄权限写入器；正常宿主不获得这些观察凭据。测试额外允许调用固定无参 TLS 会话观察过程，不开放观察表读写；生产模板不依赖该过程。

纯静态旧配置、报告故障与窄权限的联合运行、TC 网络 mTLS、证书轮换/保留、长期负载、完整数据库故障和 SDK 部署资产导出仍须按各自门禁验证。本资料不代表完整生产或全计划验收完成。
