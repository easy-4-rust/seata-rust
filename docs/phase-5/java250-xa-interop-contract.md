# 原 Java 2.5 XA 与独立 Rust TC

基线 `f87d2681a3fff4b8631381096157269e735f2add`，延续架构计划Phase5客户端兼容。Brownfield增量验收，沿用本阶段契约，不初始化规格工具。

1. 双GNU Rust1.99/1.85；固定Java2.5原客户端JAR、原DataSourceProxyXA/ConnectionProxyXA/ResourceManagerXA及原DefaultTransactionManager，源码/制品按既有摘要核对。禁止替换XA、RM handler或驱动；显式桥接只转发原协议。
2. 两个原全局commit/rollback分别执行实际MySQL UPDATE，原connection.commit只做XA END/PREPARE。TM决议前独立RR快照验证Begin/原XA分支、外部金额仍100/200、Undo0、无TC行锁，并保存XA RECOVER CONVERT XID。
3. 原JavaXA标识按独立gtrid/bqual及原formatId解码；不能套用Go的单gtrid组合编码。原XID/分支必须匹配TC持久分支和实际XA恢复记录。
4. 释放原TM决议，经原RM回调执行真实XA COMMIT/ROLLBACK。最终93/200、TC9/11、XA RECOVER为空、分支/锁/claim/Undo清零。原默认TM/RM合并配置保持，独立解码请求/合并子请求/原回执。
5. 独立核验原调用类来源、固定Java219客户端源码/三个JAR、发行依赖、执行输入、GNU制品、物理SQL/快照、实际退出及拥有者清理。反例拒绝错误XA编码/类型/资源、提前可见、缺少PREPARE、普通COMMIT替代、错误回调身份和业务重放。

只覆盖原Java正常XA两阶段互操作，不代表数据库/SDK宕机恢复、多资源/SQL、JavaTCC、原生TLS或完整Phase5–7完成。准备缓存恢复不算新行为测试，实际执行失败须保留。
