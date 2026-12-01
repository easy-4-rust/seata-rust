# Phase 5：原 Java 2.5 RM / MySQL AT 网络互操作

延续原架构计划 Phase 5 和既有 Java TM / 证书授权 / 合并执行契约，不新增规格体系。本增量是固定来源的 `V5_HOST` 实际集成证据；不把自有宿主用例当成原 JUnit 全量迁移，也不修改既有对象台账的未完成状态。

1. 使用固定 2.5.0 原 RM、DataSource、SQLParser Core JAR，校验已固定摘要、源码 JAR 与官方源码归档的逐文件一致性。缺少的 Druid 模块从同一源码归档原文编译，资源原样复制，依赖为原发行版 Druid 1.2.20。原 DefaultTransactionManager 原文编译；禁止替换原客户端、执行器、Undo、RM handler 或伪造业务回调。
2. 原 `RMClient` / `DefaultResourceManager` / `DataSourceProxy` / `ConnectionProxy` 实际执行 MySQL InnoDB UPDATE、前后镜像、分支登记、成功报告和标准 Java Undo 同事务持久化。业务库与 Rust TC 自有元数据隔离。双方走原生协议、默认 TM/RM 合并配置和显式不改字段的回环到 mTLS 桥接。
3. 控制器在一阶段之后、全局决议之前独立查询业务值、原 Undo 字节/context、TC 全局/分支/版本/载荷 SHA、原资源/分支/客户端及行锁。核对原 Java parser 可解析同一 Undo，不把字段存在或 HTTP/进程成功当作补偿成功。
4. 分别提交和回滚独立全局事务。原 SDK 接收 Rust TC 二阶段请求并由原 DataSourceManager 执行；提交等待原异步 Undo 清理完成，回滚核对业务值真正恢复。独立 SQL 核对 TC 终态及零剩余分支/锁，原分支 ID、XID 和资源的双向帧匹配。
5. Rust 1.99 与 1.85 分别运行独占现场。保留执行来源、JDK/依赖/TC 制品摘要、双向帧、一阶段与最终物理 SQL、原进程退出及带 owner 的数据库容器回收证据。失败现场保留；未执行或失败项保持开放。
6. 桥接器承担 TLS；不声称原 Java Netty 已原生支持 TLS 或验证 Java V4 签名。此处不改变 Java Undo 格式，不在原 Java 记录中强加 Rust RM 自有 SHA sidecar；既有 Rust Undo 完整性契约继续独立适用。多资源更新/多端点、实际故障恢复、Go 和完整 Phase 5–7 仍需后续验收。

原 RM 的元数据缓存还依赖原 POM 固定的 Caffeine 2.9.3；读取本机缓存、核对 Maven Central 校验和后仅复制到 D 盘。运行时固定 SHA-256，不替换缓存实现。首次缺少该依赖的现场只算夹具失败，不计为 Rust TC 缺陷 RED。
