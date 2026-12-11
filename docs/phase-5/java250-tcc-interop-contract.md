# 原 Java 2.5 TCC 与独立 Rust TC

基线 `288e93d3fa17c731f19f02a9e5c4ca737b3343cc`，延续Phase5客户端兼容。Brownfield增量联试，沿用原架构计划，不初始化其他规格体系。

1. 双GNU Rust1.99/1.85，原Java2.5 ProxyUtil/TccActionInterceptorHandler/TCCResourceManager与SpringFenceHandler，实际MySQL业务。缺失原模块从固定2.5 Maven坐标获取并核对checksum、源码JAR与官方归档；Spring5.3.39及ByteBuddy1.14.15遵循固定源码POM，不改原SDK/依赖版本。
2. 通过原ProxyUtil增强业务对象，原注解驱动资源/分支登记及上下文提取；Try后新增中文receipt，经原延迟报告更新TC持久applicationData并进入原Confirm/Cancel。夹具不手工发送分支消息或代替RM回调。
3. 原SpringFenceHandler通过原DefaultCommonFenceHandler调用，在同一Spring本地事务完成原Fence操作、业务动作记录与扣款/补款。原Fence表采用Java2.5原DDL。业务JdbcTemplate复用相同DataSourceTransactionManager绑定的物理连接。
4. 两个不同原XID/分支分别commit/rollback；Try金额93/193、Fence1，终态93/200、Fence2/3及Try+Confirm/Cancel动作。TC9/11，分支/行锁/claim/Undo清零。上下文含订单/金额/方向/中文参数和新增receipt，持久/回调原字节保留。
5. 保存原合并请求/响应、原类来源/依赖/源码、RR一致性快照、实际Fence及业务SQL事务、GNU来源、进程退出和拥有者清理。独立核验逐XID消息、上下文演变和物理同事务，离线反例拒绝错误决议、丢失receipt、Fence/业务分事务及业务重放。

本项只验证正常JavaTCC两阶段及原Fence集成，不将成功路径扩展为全部幂等/空回滚/悬挂/宕机保证。Java原生TLS、更多SQL/资源与完整Phase5–7仍开放；实际失败须保留后再定位。
