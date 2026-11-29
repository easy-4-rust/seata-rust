# MySQL AT 写入器与独立 RM 宿主的部署权限

事实源：WP05 所有写入器准入、WP07 生产权限、MySQL foundation 的 012 定义者约束通道及宿主数据库 TLS 恢复契约。本项交付部署授权资产及真实双 Rust 验收，不关闭完整生产或 Phase 5–7。

1. 分离部署者、锁定登录的元数据定义者、阶段一写入器和独立 RM 宿主。运行账号 REQUIRE X509，使用原数据库 TLS 身份检查；不授予 ALL、全局 PROCESS、TRIGGER、REFERENCES、账户管理、永久 DDL 或 GRANT OPTION。元数据定义者只获当前 schema TRIGGER、全局 REFERENCES 和固定 012 过程 EXECUTE，运行账号只可 EXECUTE；既有定义者授权/部分撤销检查继续执行。
2. 部署模板按显式业务表逐表授权，不使用 schema 通配 DML。绑定表只读；Normal Undo 仅 SELECT/INSERT/DELETE，不能改写 rollback_info；分支记录保留 INSERT/SELECT 与具体 UPDATE 列，不能删除历史或更改资源身份。宿主不得修改摘要/阶段一见证，不可访问阶段一提交尝试表；写入器仅获该表 INSERT/SELECT 和报告列 UPDATE。显式 INSERT 键赋值所需 CREATE TEMPORARY TABLES 只授予写入器。
3. 账号和口令/证书先由部署渠道创建，模板不创建用户、不含口令、不自动应用到业务库。模板 token 仅表示部署端审核后的标识和账号；运行宿主不获取渲染或授权能力。012 过程定义、账号锁定和授权由部署者维护。已有混合账号升级须停写、排空原 XID 后迁移，不对在途事务直接批量撤权。
4. 固定 MySQL/原 Java TC，双 Rust 1.99/1.85、提交/补偿运行四笔真实 rbatis 阶段一及正常功能宿主。写入器、首宿主、次宿主均用上述受限身份和实际 TLS 1.3；原业务/Undo/SHA 同事务、原锁/回调、Pending 强杀、Undo 仅空格改写拒绝、原字节恢复和原 Java parser 均保留。
5. 第二宿主保持同 PID，恢复原 Undo 字节前撤销其 undo_log DELETE。恢复字节后实际控制事务必须因 MySQL 权限拒绝而失败，业务仍为阶段一值、Normal Undo/SHA 与控制终态不变，Pending 保留。撤权期间 readiness 仍只反映数据库绑定与网络登记，不声称验证业务权限；live/认证保持。恢复同一权限后同进程原 TC 重试完成相同 XID/BranchId。补偿方向证明已尝试的业务回滚与 Undo 删除不能半提交。
6. 逐账号真实验证永久建表/改表/删表、账号管理、GRANT、全局变量、系统表/原 InnoDB 字典、绑定写入、Undo 改写、历史删除、宿主摘要/提交尝试表等权限拒绝，必须先证明 TLS 登录与绑定读取成功，且错误为权限错误。独立管理员保存 SHOW GRANTS、账号 X509/锁定状态、过程定义和授权元数据。旧宽权限账号须被同一边界检查实际检出，不能只按模板文字声称最小权限。
7. 延长故障期间允许同 PID 的正常 RM 网络重连。Windows 现场在每个原 SDK 连接被接受时通过内核 TCP 表记录实际 client_port 与 OwningPid，只接受原生产者、首宿主、次宿主三个拥有者。每代 RM 登记必须原 TC 确认，次宿主所有代际的回调与响应按原连接/请求逐一配对；不能将额外连接按顺序猜成另一个宿主或只放宽连接数量。
8. 运行身份和部署身份属于信任域，不宣称仅凭 SQL 权限强制所有外部写入器经过 TC；运行者能直接写获授权的业务表。完整写入器封闭、生产证书生命周期、Linux/长负载与总生产门禁仍开放。本项仅验收已列 AT 分离部署权限，并明确记录临时表的 schema 级权限及锁定定义者的跨 schema 外键可见性权限。

内核观测采用 [GetExtendedTcpTable](https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable) 和 [MIB_TCPROW_OWNER_PID](https://learn.microsoft.com/en-us/windows/win32/api/tcpmib/ns-tcpmib-mib_tcprow_owner_pid)，只保留本夹具回环端口的唯一 Established 连接，不导出其他进程的 TCP 表。
