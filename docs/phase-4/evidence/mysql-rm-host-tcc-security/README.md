# TCC 分离授权与 MySQL TLS 基础矩阵

按 [安全合同](../../mysql-rm-host-tcc-security-contract.md) 和 [部署说明](../../../../deploy/mysql/README_TCC.md) 验收。独立复核结果见 [validation.json](audit-20261201/validation.json)，范围见 [scope.json](audit-20261201/scope.json)。全部计划、完整宿主门禁和完整安全门禁仍未完成。

| 报告策略 | 合格运行包 | 全局事务 / 分支 / 报告 / 强杀接管 |
|---|---|---|
| delayed | [20261201_012701_d566d976](20261201_012701_d566d976/result.json) | 8 / 16 / 8 / 4 |
| immediate | [20261201_014224_cfb965b5](20261201_014224_cfb965b5/result.json) | 8 / 16 / 16 / 4 |

每组均执行 Rust 1.99.0、1.85.0 GNU、原 Java TC/MySQL 的提交/回滚、正常/业务锁等待强杀恢复。合计 16 笔全局事务、32 分支、24 次报告、8 次接管；实际业务 SQL 的连接 ID 对应 Try 写入器、原 RM、恢复 RM 三个独立身份，实际会话和 TC 数据库会话均核对 TLS1.3/密码套件。原帧、日志、上下文 SHA、SQL 和终态由独立 verifier 复核。

324 项真实权限探测包含 216 项拒绝；8 次跨角色错误口令登录实际返回 1045。20 次 TLS 启动拒绝覆盖双版本、两策略的错根、错 SAN、缺客户端证书、错误签发客户端证书和错误口令，均在 database_connect 阶段失败；同网络正向陷阱可达，失败启动未联系 TC、未创建分支日志。18 项重算摘要的语义篡改控制全部拒绝，包含宽授权、允许改历史、共享口令、降级 TLS、错误业务身份、提前联系 TC、写入器凭据泄漏、挂载服务器私钥和公开证据泄漏。

角色独立随机口令只保留在 Git 外私有运行材料中；公开证据使用脱敏值及独立摘要绑定，verifier 扫描公开文件及 ZIP 内容检查泄漏。应用 REQUIRE X509，TC 数据库 REQUIRE SSL；正常 RM 只有自己的口令和只读客户端材料，服务端私钥不挂载到应用进程。元数据过程由锁定的专用定义者执行。实际 SHOW GRANTS、允许/拒绝 SQL 与会话来源均保留。客户端证书为夹具共享证书，此轮不证明按证书主体区分角色；TC 原生事务网络仍非 mTLS。测试生产者另有 root 只读观察连接，用于独立核验，不能把生产者测试进程宣传为无管理凭据。

64 次健康状态转换、20 项 GNU 组件复查、124 个只读探测会话均通过。Windows 两版本目标包各 22 passed / 0 failed / 6 ignored；两版本 Windows/GNU 相关严格 Clippy 通过。897 个生产 Rust/Cargo 文件逐字节等于基线 5e8320ffa81d57939f95b2159d623011fac83f12；新增交付为分离授权模板与部署指南，测试/工具支持真实验收。完整工作区、AT/XA 和 Windows 安全宿主现场本轮未重跑。

首轮单版本烟测 [20261201_011059_8abd5df4](20261201_011059_8abd5df4/qualification.json) 因未覆盖独立凭据及完整矩阵不合格。控制器在 immediate 的源快照阶段遇到 E 盘空间不足，[20261201_013759_13c05836](20261201_013759_13c05836/qualification.json) 未启动 Docker 或事务。保留失败现场和原控制器日志；delayed 未重跑，仅失败前置的 immediate 改用 E 盘独立运行目录后完成，运行输入字节相同。合格性来自两组实际运行及独立复核，不声称整段控制器成功。详情见 [controller-recovery.json](audit-20261201/controller-recovery.json)。四个现场合计 101 个已跟踪容器均清理，独立复查各所有者标签剩余零。保留数据与反例副本仅作 NTFS 无损压缩，未删证据。

复核命令（语义反例重检依赖本机 D 盘保留副本）：

```powershell
python -B tools/formal-source-junit/verify_tcc_security_increment.py docs/phase-4/evidence/mysql-rm-host-tcc-security/audit-20261201 --controls
```

报告丢失/取消/明确拒绝与窄授权的联合运行、TC 网络 mTLS、证书轮换与保留、长期负载、完整 TC 数据库故障、SDK/TCC 交付资产以及 WP05/WP07/Phase4、Phase5–7 的其余验收继续开放。
