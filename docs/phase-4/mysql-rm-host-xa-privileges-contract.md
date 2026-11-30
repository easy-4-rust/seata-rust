# XA 分离部署授权与元数据可见性

延续正常 XA 宿主及双 TLS 契约，本增量提供显式部署模板和实际权限验收，不新增生产 API，不修改原 TC 或默认 AT 门禁。

1. 写入器仅获选定业务表 CRUD、五张协议表 SELECT/INSERT 及固定元数据过程 EXECUTE；另显式授予所选 schema LOCK TABLES，以保留当前 FOR UPDATE 门闩且不扩大协议写权限；没有协议 UPDATE/DELETE、永久/临时 DDL、PROCESS、TRIGGER、REFERENCES、XA_RECOVER_ADMIN 或 TC 服务表权限。它仅负责第一阶段，不承担二阶段回调；合并部署必须显式合并宿主权限。
2. 独立宿主没有业务表 DML/SELECT；协议表仅 SELECT，原分支表与 guard 可 INSERT，原分支仅 UPDATE phase/completed，Prepare 证据仅 UPDATE phase；保留相同 schema LOCK TABLES；不获见证/生产者证据/登记 INSERT、任意身份改写或历史删除。显式全局 XA_RECOVER_ADMIN 用于现有恢复 API，是管理权限，不能描述为 schema 内隔离；运行身份和专用实例/网络信任域须由部署管理员管理。
3. 复用原 012 固定 READS SQL DATA/SQL SECURITY DEFINER 元数据过程；名字保留原 AT 历史命名。专用定义者 ACCOUNT LOCK，只获当前 schema TRIGGER、全局 REFERENCES 和本过程 EXECUTE。运行账号不得直接获得这些元数据管理权限，不允许绕过现有结构、触发器和双向跨库外键检查。
4. 双 Rust 的真实宿主/XA 双 TLS、正常提交/回滚及 Pending 强杀接管共八笔；生产者实际改用受限写入器。逐账号保存完整 SHOW GRANTS、实际禁止操作及 TLS 身份；部署模板不得含口令或隐式撤销既有部署权限。
5. 组件验证业务 CRUD、宿主协议表隐藏触发器/跨库入站外键、业务隐藏约束及固定过程撤权后的拒绝与恢复。管理员观察者与运行账号分离，不将夹具 root 的成功算作受限账号成功。
6. 授权发生在自有夹具内，实际账号从清空既有权限的身份开始；TLS init_connect 观察过程的额外 EXECUTE 只属于测试，不进入生产模板。首次失败、实际错误与清理均保留。

该 profile 不承诺全部 XA 状态/写入器形态、任意 MySQL 版本、权限动态健康检查、生产上线、证书撤销/长期负载或全计划完成。原 TC 数据库故障与完整 Phase 4/WP07 继续开放。

补充物理前提：MySQL FOR UPDATE 需要 SELECT 及 UPDATE/DELETE/LOCK TABLES 之一。选择 LOCK TABLES 保留原门闩，不增加协议列改写；它允许锁定当前账号有 SELECT 的表并影响可用性，不能宣称运行身份没有显式锁能力。禁止操作增加无 SELECT 表的锁拒绝，实际协议锁读须成功。

原 TC 可向 XA 登记通道发送单向 AT Undo 保留消息（111）。验证器须按固定 Java codec 完整解析，并仅接受同资源、AT、当前 7 天、单向、原已登记 RM 通道；仍计入原帧/字节验证。XA 宿主的实际数据库命令不得出现 Undo/AT 表操作，不能因该消息跳过原 XA 终态或误启用 AT 清理。
