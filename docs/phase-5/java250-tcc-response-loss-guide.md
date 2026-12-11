# 原 Java TCC 已执行响应丢失后的重试

[验收契约](java250-tcc-response-loss-contract.md)已由双 GNU Rust1.99／1.85 与固定原 Java2.5、原 Spring Fence、真实 MySQL 验证。[1.99现场](evidence/java250-tcc-response-loss-20261211_150804_30523ca9/)、[1.85现场](evidence/java250-tcc-response-loss-20261211_150822_efdde5a8/)及[独立总审计](evidence/java250-tcc-response-loss-20261211_150804_30523ca9/audit.json)保留原帧、持久状态和业务证据。

每版两个原 XID 各完成提交与回滚。自有 mTLS 运输夹具在接到原 Java 首次 CommitResponse／RollbackResponse 成功帧后各丢弃一次，不改消息、不制造成功、不调用业务方法、不关闭连接。第二次原成功响应在运输端暂缓，观察者完成原分支持久状态快照后放行。

| 阶段 | 提交全局状态 | 回滚全局状态 | 修订 | 原业务/Fence | 调度尝试 |
|---|---|---|---|---|---|
| Try 与原延迟报告完成 | Begin 1 | Begin 1 | 3 | 93／193，Fence1 | 0 |
| 原二阶段响应丢失 | Committing 2 | Rollbacking 4 | 4 | 93／200，Fence2／3 | 0 |
| 原重试响应放行前 | CommitRetrying 3 | RollbackRetrying 5 | 6 | 保持93／200、原Fence | 1 |
| 原重试响应送达后 | Committed 9 | Rollbacked 11 | 9 | 保持93／200、原Fence | 1，任务关闭 |

八阶段 RR 一致性快照逐字核对派生 globals、branches、locks、claims、receipts、business、schedule 七组数据。两版各 18 个连续修订回执，最终分支／行锁／claim／Undo 为零；每版两个原回调各执行两次，使用同一 RM 连接、同一原 XID／分支／资源／applicationData，第二次 wire ID 独立。登记上下文不含 receipt，原默认 AT 延迟报告将中文 receipt 原字节持久并进入所有 TCC 回调。

实际 MySQL 日志证明首次 Try 与 Confirm／Cancel 共四个 Fence／动作／业务同事务，原三条业务 UPDATE 各一次。重复回调的两个独立本地事务只锁定读取原 Fence 后提交，没有再次插入动作或更新业务。业务动作表的唯一键不是幂等证明的唯一依据；实际原成功响应、原业务方法记录和四次 Fence 读取及重复事务无写入共同核对。

1.99 原进程 PID65296、1.85 PID70284 持续运行到正常关闭；TC 为容器 PID1，没有重启或杀进程。TC 先返回原 CommitRetrying／RollbackRetrying，原 TM 通过状态查询观察最终完成。两版分别 23／24 对事务调用、19／20 组原合并消息，差异来自实际轮询次数，不强行改写成固定计数。

每版 329 个执行输入、223 个实际依赖、310 个固定客户端源码对应关系及 75 个原模块／资源核对；实际类加载位置、增强代理、原 SDK 版本和 GNU604 制品来源均通过。生产 Rust、依赖版本、数据库结构、原 Undo 格式未变；本轮复用前一增量已经核验的 GNU 制品，没有重新宣称执行完整工作区测试。

每版 28 项离线复制证据反例全拒，共 56 项：包含把实际已送达响应冒充丢包、修改丢弃原帧、擦除持久尝试、未收到重试响应便改为终态、重复 wire ID、缺失原重复 Fence 读取、错误分支／上下文／决议、业务重放和物理事务拆分。反例只改证据副本，不访问真实 SDK 或数据库。

[清理回归](evidence/java250-tcc-loss-cleanup-20261211_151137_f30579f4/result.json)执行真实 runner finally AST，使用模拟进程 stop 保留原异常对象；实际六个拥有者容器的正常退出、镜像／标签和不存在检查在现场命令中核对。该模拟检查不冒充容器故障注入。

显式运输 mTLS 不等同 Java SDK 原生 TLS。此现场只证明同一原 Java 进程中原 Fence 对已执行响应丢失的重试安全；空回滚／悬挂、Java进程死亡、TC死亡、数据库失败和完整 Phase5–7 仍需后续交付。
