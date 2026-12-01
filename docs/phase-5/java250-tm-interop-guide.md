# 原 Java 2.5 TM 与 Rust TC 联试

原 Java `DefaultTransactionManager` 从固定 2.5.0 官方源码归档原文编译；Netty 客户端、V1 编码器、SeataSerializer、配置和发现来自对应发行版。自有代码只负责调用原 API、显式配置和回环到 mTLS 的字节透传，不替换 SDK 类或协议字段。类加载来源、原源码和每个发行版依赖 JAR 均留有摘要。

实现前的 [真实默认合并 RED](evidence/java250-rust-tm-20261201_181913_c8506079/failure.json) 保留原注册成功帧、随后 oneway 合并帧、原 SDK 超时和数据库零全局事务。此前另一次因 PATH 选到 Java 8 而失败的现场只是夹具配置错误；后续固定 JDK 17，不把该失败计作产品行为 RED。

## 执行范围

两套 Rust 工具链各运行无合并及默认合并两组独占现场。每组先串行提交/回滚两个全局事务，再让八个调用线程同步经过 Begin、混合 Commit/Rollback、Status 三阶段。每组共十个不同 XID、三十次原 SDK 调用；调用方逐项检查原 API 返回结果。

默认合并保持原 SDK 的 oneway `MergedWarpMessage`。Rust TC 回复同一父编号的 `MergeResultMessage`，按原子请求顺序返回结果。普通 oneway 不获得回复能力。准入一次预留父和全部子编号，校验失败不产生业务写入；编号预算包括注册和合并父信封。

TC 顺序独立执行每个子请求，逐项检查角色、应用、组和资源权限。该批次不构成数据库原子事务：明确拒绝可以与其他成功子结果共存；未知提交结果沿原错误路径关闭通道，已经持久化的子请求结果保留。

独立 Python 解码原生双向帧，检查父编号、完整子编号、信封、顺序、响应类型、XID 和终态；再以物理 SQL 核对每个 Begin 名称与所返回 XID 的对应关系、十个终态、版本三、载荷 SHA-256、三十条回执以及零分支/锁。默认合并必须观察到实际多子请求帧，配置开关本身不能作为证明。

真实数据库反例覆盖空批次、缺少编号、重复编号、父子碰撞、注册编号重用、嵌套、混入注册和超预算；通过 EOF 和数据库零写入同时验证拒绝。合法混合批次验证成功 Begin 与被拒绝的 TM 分支登记分别返回成功和失败；之后复用一个历史子编号使整批拒绝，包括其中的新编号子请求。

## 重放

在已有固定发行版、JDK 17、双 Rust 工具链及缓存测试镜像的本机环境执行：

```powershell
python -B tools/formal-source-junit/java250_rust_tc_tm.py 1.99 false
python -B tools/formal-source-junit/java250_rust_tc_tm.py 1.99 true
python -B tools/formal-source-junit/java250_rust_tc_tm.py 1.85 false
python -B tools/formal-source-junit/java250_rust_tc_tm.py 1.85 true
python -B tools/formal-source-junit/tc_merged_mysql_matrix.py
python -B tools/formal-source-junit/tc_merged_gnu_matrix.py
```

脚本只使用 D/E 盘工作目录，创建带 owner 标记的独占数据库/测试容器，结束后检查进程退出和容器不存在。GNU 矩阵还执行真实 TC SIGKILL 恢复及 PID 1 的 SIGINT/SIGTERM。审计脚本为 `tc_merged_audit.py`，参数依次为 GNU 现场、Windows 数据库现场和四个 Java 现场。

## 验收边界

桥接器显式承担 TLS 1.3、服务端 SAN 校验和客户端证书出示；原 Java Netty 连接只接入本机回环。此结果不证明 Java SDK 自带 TLS，也不提供 Java V4 签名校验。TC 使用既有叶证书授权模式。

当前证据只覆盖上述 TM 配置、单端点和事务操作；原 Java RM/业务 SQL、多端点重连、合并批次中途未知结果的专门故障注入、Go SDK 及完整协议仍需后续现场。旧记录兼容、其他事务模式、集群与 Phase 6–7 继续按原总计划验收。该增量不代表全计划完成。
