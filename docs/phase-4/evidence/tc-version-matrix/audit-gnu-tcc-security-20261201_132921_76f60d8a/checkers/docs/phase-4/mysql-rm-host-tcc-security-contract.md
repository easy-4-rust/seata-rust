# TCC 正常宿主的分离授权与数据库 TLS 验收

沿用正式宿主合同、019 Fence 与 020 上下文协议，不改变 Rust 公开接口或默认 AT/XA 行为。

1. 部署管理员先安装表和 012 约束元数据过程。专用定义者必须 ACCOUNT LOCK，仅得到既有 metadata 模板的 TRIGGER/REFERENCES/EXECUTE；应用身份只获该过程的 EXECUTE，不能用 PROCESS 或直接系统字典读取绕过元数据可见性要求。
2. Try 写入器和两个先后接管的 RM 数据库账号均 REQUIRE X509；各角色独立随机口令，公开证据脱敏并保留不可逆绑定，恢复口令登录写入器必须实际拒绝。TCC 两阶段都允许实际业务表 CRUD；仅 Try 写入器可 INSERT 上下文版本，RM 仅可 SELECT。Fence 两方可 SELECT/INSERT，只有 RM 可 UPDATE(status)。任何运行账号均不得改 Fence 身份/参数、UPDATE/DELETE 上下文或 DELETE Fence。运行账号没有 schema DDL、系统管理、过程改写或 TC 表访问权限。
3. 保留既有 SELECT FOR UPDATE 门闩；必要 LOCK TABLES 只授权目标 schema，并实际拒绝锁定无 SELECT 的其他表。此锁权限是可用性信任边界，不能宣传为无显式表锁能力。模板不创建账号、不设置口令、不自动撤旧权，使用前必须审查完整 SHOW GRANTS 与额外角色。
4. MySQL 强制 TLS1.3 和 secure transport，Rust 正常生产者/宿主使用 VerifyIdentity、可信 CA 和客户端证书；TC 的数据库连接亦使用 VerifyIdentity。服务端私钥不挂载到业务进程，TC 只接收其数据库信任材料。独立只读观察必须记录实际账号、TLS 版本、密码套件与连接 ID，不能以配置值替代握手证据。
5. 错根、错 SAN、缺客户端证书、错误签发客户端证书和错误口令，双 Rust 均须在 database_connect 阶段拒绝；实际正常 TCC 启动入口不得联系 TC 或创建分支日志，原资源无副作用。
6. delayed/immediate、双 Rust、提交/回滚、正常/真实业务锁等待强杀接管均执行原 TC 事务。Try 业务会话必须属于写入器，原宿主/接管宿主业务会话属于相应 RM；恢复不得通过取得额外权限、删除历史、重放 Try 或改写原上下文完成。对授权边界执行真实 SQL 允许/拒绝与旧宽授权反例，独立复核原帧、SQL、日志、上下文摘要及容器清理。

该基础矩阵不自动完成报告丢失/取消/明确拒绝与窄权限的联合运行、TC 网络 mTLS、证书轮换/保留、长期负载、完整 TC 数据库故障或 WP05/WP07/Phase4、Phase5–7。各项未完成验收继续开放。
