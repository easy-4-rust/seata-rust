# 原 Java RM 与 Rust TC 的真实 MySQL AT 联试

[验收契约](java250-rm-interop-contract.md)和[独立审计](evidence/java250-rust-rm-20261201_190557_757e4a86/audit.json)记录 Rust 1.99/1.85 的两个最终独占现场。Rust 生产源、Cargo 依赖和持久格式均保持本轮基线 `bd509db68`；新增内容为原 Java 宿主、运行控制器、独立协议/SQL 校验器和证据。

## 实际调用链

```mermaid
sequenceDiagram
    participant C as 独立验收控制器
    participant J as 原 Java TM/RM 与 DataSourceProxy
    participant B as 显式回环到 mTLS 桥接
    participant T as 独立 Rust TC
    participant M as 真实 MySQL
    J->>B: 原 TM/RM 注册与 Begin
    B->>T: 原生帧原字节
    J->>M: UPDATE 与前后镜像，原本地事务尚未提交
    J->>B: 原分支登记
    B->>T: 默认 oneway 合并帧
    T->>M: 分支、版本、摘要、行锁与登记回执
    T-->>B: 原分支编号
    B-->>J: 原字节透传登记结果
    J->>M: UPDATE 与原 Java Undo 同事务提交
    J->>B: 原一阶段成功报告
    B->>T: 默认 oneway 合并帧
    T->>M: 分支状态、摘要、版本与报告回执
    J-->>C: 一阶段完成，等待决议释放
    C->>M: 独立观察业务、Undo、TC 会话和行锁
    C-->>J: 释放 Commit 或 Rollback
    J->>B: 原 TM 全局决议
    B->>T: 原生请求
    T->>B: 同一原分支二阶段请求
    B->>J: 原字节透传给原 RM handler
    J->>M: 原异步 Undo 清理或实际反向 UPDATE
    J-->>T: 原二阶段响应，经同一桥接通道
    C->>M: 核对终态、业务值与零残留
```

顺序图表示本次两个正常用例。Undo 和 TC 元数据位于同一独占 MySQL 实例的不同 schema，实际由各自原事务管理；两者没有被包装成一个数据库原子事务。桥接器只转发原 SDK 帧，承担显式 TLS 1.3、SAN 和客户端证书验证，不改写应用、资源或事务字段。

## 观察结果

| 用例 | 业务初值 | 一阶段持久值 | 最终业务值 | TC 版本 | 最终 Undo / 分支 / 行锁 |
|---|---:|---:|---:|---|---|
| 原 Java Commit | 100 | 93 | 93 | 3 → 7，Committed | 0 / 0 / 0 |
| 原 Java Rollback | 200 | 193 | 200 | 3 → 7，Rollbacked | 0 / 0 / 0 |

两套工具链结果相同，每版实际十次 TM/RM 调用、十个默认合并帧和两个 Rust TC 发出的二阶段请求。每个一阶段现场有一个原 Java Undo、一个已成功报告的分支、一个行锁及锁声明；原 Undo parser 初始化后解析同一字节，独立校验器再核对 JDBC 类型、主键、UPDATE 的前后镜像、资源、原 XID/分支 ID 和报告清空应用上下文的语义。最终每版十四条元数据回执，原 Java 异步提交清理被等待至实际完成；回滚业务值由独立 SQL 确认恢复。

每个最终现场的 321 个执行输入与当前字节一致。原 Druid 模块及 DefaultTransactionManager 共 74 个文件从固定 2.5.0 归档原文提取；三个 Maven 原客户端模块对应 219 个 Java 来源。实际运行类路径为 217 个 JAR：212 个原 seata-server 运行时 JAR、三个原客户端 JAR、MySQL JDBC 和原 POM 的 Caffeine 2.9.3。Caffeine 还与发行归档中 namingserver 的副本一致。类加载来源均记录在 `actor/origins.txt`。

计数勘误：此前 TM 增量文档把整个发行归档内多个服务的 234 个去重 JAR 名称写成了实际运行时数量；实际 TM 类路径清单为 212 个，本轮已更正对应交付记录。

两个最终现场的 Java/桥接器、TC 均成功退出，两个 owner 标记数据库容器均删除并检查不存在。首次缺少 Caffeine 和随后自有 parser 观察代码缺少 `init()` 的失败保留为夹具错误，没有将其算作 Rust TC 缺陷 RED。中间成功探测现场同样保留，最终审计只采用两套工具链的固定输入现场。

## 重放与校验

本机固定 JDK、发行归档、三个原客户端 JAR、JDBC/Caffeine 和缓存镜像准备好后执行：

```powershell
python -B tools/formal-source-junit/java250_rust_tc_rm.py 1.99
python -B tools/formal-source-junit/java250_rust_tc_rm.py 1.85
python -B tools/formal-source-junit/java250_rm_verifier_controls.py <第一组现场目录>
python -B tools/formal-source-junit/java250_rm_audit.py <第一组现场目录> <第二组现场目录>
```

四项离线校验器反例包括错误父响应编号、错误回调分支 ID、TC 载荷摘要损坏，以及同时改写 SQL 观察与宿主记录的 Undo 前镜像。它们验证证据检查能拒绝错误；不代表原 Java RM 增加了 Undo 防篡改能力。

## 继续开放

本增量为 `V5_HOST`，没有把自有宿主用例冒充源 JUnit 全量迁移。现有 SQLParser 对象台账仍为 14 IMPLEMENTED / 5 PARTIAL / 12 MISSING，完整源码测试与资产分母继续保持原要求。

当前只验证单资源、单端点的两个正常 UPDATE；实际 Java RM/TC 崩溃恢复、重连、多资源登记、更多 SQL/模式、Go、完整协议和 Phase 6–7 仍开放。原 Java SDK 原生 TLS、Java V4 签名和全计划完成均未声明。
