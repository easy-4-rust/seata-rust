# TCC 报告故障与分离授权/TLS 联合验收

沿用 [宿主合同](mysql-rm-host-tcc-contract.md) 和 [安全基础合同](mysql-rm-host-tcc-security-contract.md)，不改变业务协议、默认模式或生产 Rust 接口。此增量验证故障与安全条件同时成立，不替代安全总门禁。

1. delayed/immediate × report_lost/report_cancel/report_reject × Rust 1.99/1.85 × normal/recover，共 24 笔回滚、48 分支、24 份原报告、12 次真实锁等待强杀接管。保持唯一 Begin/注册/全局 Rollback，禁止重放 Try、报告或提交未知结果。
2. 实际 Try SQL 使用独立 X509 写入器，原宿主和接管宿主使用各自 RM 身份；原 TC 数据库使用独立 tcc_tc、VerifyIdentity 和实际 TLS1.3。保留分离授权、真实 SQL 拒绝、错误证书/口令启动拒绝、私钥挂载与凭据隔离检查。
3. 丢失和取消只持有/丢弃原成功响应；取消须先确认原业务物理连接消失。明确拒绝只对实际 TLS TC 账号 branch_table 撤销 UPDATE，验证真实 1142，转发原 FailedStore(18)，恢复同一账号权限后完成同一全局事务回滚，不伪造响应或改用管理员执行 TC 存储。
4. 未确认 Try 不提交。未知结果使用原 TC 已持久化版本回调；明确拒绝使用原注册版本。动态分支保持空回滚 Fence Suspended，静态分支真实 Cancel。上下文历史、原日志 Pending、回调原帧、业务实际会话与终态独立复核。
5. 每组保留重算目录摘要后的故障与安全语义反例，必须拒绝错误响应、重放、错误回调、错误 Fence、未确认提交、宽权限、凭据共享/泄漏、TLS 降级、错误业务身份或服务端私钥挂载。
6. 清理所有跟踪容器并复查 owner 标签为空；仅对新建独占目录或已无容器使用的保留数据作 NTFS 无损压缩，不删除证据或改写历史。运行输入快照和编译 ELF 的 SHA 保持。

TC 网络 mTLS、证书轮换/保留、长期负载、完整数据库故障、WP05/WP07/Phase4 及 Phase5–7 继续开放。测试生产者 root 观察连接与共享夹具客户端证书的限制继续适用。
