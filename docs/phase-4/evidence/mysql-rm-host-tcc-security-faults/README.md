# TCC 报告故障与分离授权/MySQL TLS 联合验收

对应 [联合合同](../../mysql-rm-host-tcc-security-faults-contract.md)，沿用 [安全基础合同](../../mysql-rm-host-tcc-security-contract.md)。六组各自通过原 TC 现场与独立故障/安全检查；最终统一复核结果见 [validation.json](audit-20261201/validation.json)。完整计划、完整宿主和安全总门禁继续开放。

| 报告策略 | 故障 | 合格运行包 | 事务 / 分支 / 强杀接管 / 证据反例 |
|---|---|---|---|
| delayed | report_reject | [20261201_020601_50548fb3](20261201_020601_50548fb3/result.json) | 4 / 8 / 2 / 15 |
| delayed | report_lost | [20261201_021232_4b540d52](20261201_021232_4b540d52/result.json) | 4 / 8 / 2 / 15 |
| delayed | report_cancel | [20261201_021622_7dd413ee](20261201_021622_7dd413ee/result.json) | 4 / 8 / 2 / 15 |
| immediate | report_lost | [20261201_022022_29155cf2](20261201_022022_29155cf2/result.json) | 4 / 8 / 2 / 15 |
| immediate | report_cancel | [20261201_022410_20084359](20261201_022410_20084359/result.json) | 4 / 8 / 2 / 15 |
| immediate | report_reject | [20261201_022750_8dea833b](20261201_022750_8dea833b/result.json) | 4 / 8 / 2 / 15 |

每组覆盖 Rust 1.99.0/1.85.0 GNU、正常/真实业务锁等待强杀恢复；合计 24 笔回滚、48 分支、24 次报告、12 次接管。丢失/取消共丢弃 16 份原成功响应，其中 8 次取消任务；明确拒绝共 8 份原 FailedStore(18)。代理没有伪造响应或改写字段。每笔只有原 Begin、两个注册和唯一全局 Rollback，不重放 Try 或报告。immediate 首次报告失败即停止，未执行第二次报告或 final。

明确拒绝直接对实际 TLS TC 账号 tcc_tc 的 branch_table 撤销 UPDATE，实际返回 1142；原 TC 产生 FailedStore 后按原帧转发，恢复同一账号权限后完成回滚。未知结果保留错误类型并使用 TC 已持久化上下文回调，明确拒绝使用原注册上下文；两种情况的未确认 Try 均不提交，动态分支空回滚为 Suspended，静态分支实际 Cancel。取消先于代理释放响应，原业务物理连接消失。原 Pending 日志、上下文历史 SHA、原回调参数与最终业务/Fence 均独立核对。

972 项真实权限探测含 648 项拒绝；24 次跨角色错误口令登录拒绝，60 次 TLS 启动拒绝覆盖错根、错 SAN、缺/错误客户端证书和错误口令，均停在 database_connect、未联系 TC/创建日志。同网络陷阱正向可达。Try、原 RM、接管 RM 使用独立账号，实际 SQL 连接 ID 与 TLS1.3/密码套件逐一对应；TC 数据库也使用自己的账号和 VerifyIdentity。保留窄授权、锁定元数据定义者、只读客户端材料挂载、角色口令脱敏/摘要绑定与公开 ZIP 凭据泄漏扫描。

90 项重算目录摘要的证据语义反例全部由各组检查器拒绝：36 项故障事实篡改、54 项权限/会话/TLS/凭据/私钥挂载篡改。原反例完整保留在 D 盘，不把包含故意泄漏口令的反例副本提交 Git。合计 96 次健康状态转换、60 项实际 GNU 组件复查、372 个只读探测会话。GNU ELF 复用基线编译产物并实际重跑，逐项校验 SHA；897 个生产 Rust/Cargo 文件等于 b6e2bdae3d9772ddca4f778fefa6cc845a0595e9。Windows 目标包/Clippy、完整工作区、AT/XA 和 Windows 安全宿主本轮未重跑，前轮日志仅作为历史证据。

两轮 MySQL 初始化失败均未进入 TC/事务：首轮明确磁盘写入错误，第二轮性能表初始化失败。错误日志、部分控制器日志与现场保留，没有把它们列为合格运行；独立清理各一个容器。对保留构建缓存、历史证据与终态数据作 NTFS 无损压缩后恢复容量，运行已通过的组按记录跳过，没有重跑合格组的事务。后续串行运行成功。详情见 [controller-recovery.json](audit-20261201/controller-recovery.json) 和 [storage-maintenance.json](audit-20261201/storage-maintenance.json)。198 个合格运行容器及 2 个初始化失败容器均清理，完整 owner 标签独立复查为空。上一轮清理复查曾误用标签后缀，本轮已用完整标签重检并保留 [修正记录](audit-20261201/prior-security-cleanup-correction.json)，原逐容器删除事实不变。

复核命令（--controls 依赖本机 D 盘保留反例和 E 盘运行材料）：

```powershell
python -B tools/formal-source-junit/verify_tcc_security_fault_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-security-faults/audit-20261201 --controls
```

历史现场按各自提交及源码快照解释；严格 verifier 同时核对当前运行输入，后续工具修改不能把旧现场冒充新输入执行结果。测试生产者仍有 root 观察连接；客户端夹具证书共享，本轮不证明证书主体角色隔离。TC 原生事务网络仍非 mTLS。证书轮换/保留、长期负载、完整 TC 数据库故障、SDK/TCC 完整资产及 WP05/WP07/Phase4、Phase5–7 其余验收继续开放，不能据此宣称生产安全总门禁完成。
