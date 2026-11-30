# 正常 XA 宿主数据库 TLS 联试

对应 [契约](../../mysql-rm-host-xa-database-tls-contract.md)与[机器清单](../../mysql-rm-host-xa-database-tls.json)。本增量属于实际宿主边界验证（V5_HOST）和指定证据反例验证，不代表 Java 完整迁移或整个生产安全门禁完成。生产 Rust、依赖、默认 AT 行为及提交门禁未修改。

## 已执行

- `20261130_181849_8f21a162`：双 GNU Rust 1.99/1.85、原版 Java TC、实际 MySQL，八笔 XA 全局事务，覆盖每版正常提交/回滚及原 Pending 后宿主 SIGKILL、同日志替换实例提交/回滚。
- MySQL 实际强制 TLS 1.3；宿主使用 VerifyIdentity 和 REQUIRE X509 账户。原 Java TC JDBC 与 Rust 生产者也校验服务端身份。数据库定义者在 init_connect 中采集的 626 条宿主连接记录全部为 TLSv1.3，cipher 为 TLS_AES_256_GCM_SHA384；按场景核对初始/接管账户，正常退出后独立 root 查询确认两账户活动会话归零。连接记录数不是业务事务数。
- 两个版本分别执行错误 CA、错误 SAN、缺少客户端证书、错误客户端证书、错误口令，共十次真实宿主拒绝。退出码 1、固定 database_connect 脱敏错误，独立 TC TCP 陷阱无连接，实际分支日志未创建。错误 SAN 在运行中替换服务端证书并 RELOAD TLS，随后恢复原证书。
- 原 XA 三分量、五表、资源登记、生产者 RM 先退出、正常宿主回调、单次原生终结、物理终态和 CRC 日志均经独立核验。每版另运行两项数据库绑定测试，包含结构/缺表、detached prepare/持久性及真实 MDL 等待取消；二十八个只读检查连接和取消后的独立回滚关联通过。
- [同源原路径回归](../xa-linux-normal-host/20261130_182032_4331ed4d)：关闭数据库 TLS 开关后另八笔原正常/强杀接管事务通过，仍覆盖双版本、双方向以及绑定取消矩阵。
- 五十八项重算目录摘要后的证据削弱均拒绝：TLS 十四、宿主十八、通用十四、连接关联/类型化结束十二。四份原始报告见 `audit/*-controls.json`。

GNU 双版本相关包 all-targets 严格检查通过，构建命令和日志在 `audit/`。本轮没有重跑完整工作区或 Windows 事务；使用上轮已验证生产实现，新增测试配置选择和运行器。各运行包冻结源码及 catalog；旧提交现场按其原提交审查，当前源码使用上述两个新运行包。

## 证据与清理

版本化现场保留公开证书、配置、实际进程/挂载、原 TC 日志、原协议帧、数据库观察及错误输出。生成的私钥和 Java truststore 只留 E 盘自有运行目录，不进入版本化证据。`audit/` 是运行后补充材料，包含反例报告、构建日志、控制器副本和清理复查，不混入运行前输入。

TLS 现场三十四个、原路径现场二十四个自有容器均逐一验证 owner/image 后删除，并用实际 `seata.xa-linux.owner` 标签再次查询为空；数据目录保留。还修正了上一轮补充清理复查使用错误 XA 标签的问题，以正确标签重查三个历史 XA owner 也均为空，更新其补充目录摘要；未改历史运行包。

账户仍有夹具所需的宽权限。本次不关闭 TC mTLS/XA 组合、证书轮换/撤销、最小授权、长期负载、原 TC 共享数据库故障、WP05/WP07、完整 Phase 4 或后续阶段。

## 复核

从仓库根目录执行：

```powershell
python -B tools/formal-source-junit/validate_linux_xa_database_tls.py docs/phase-4/evidence/xa-linux-normal-host-database-tls/20261130_181849_8f21a162
python -B tools/formal-source-junit/validate_linux_xa_environment.py docs/phase-4/evidence/xa-linux-normal-host/20261130_182032_4331ed4d
python -B tools/formal-source-junit/validate_xa_binding_retirement.py docs/phase-4/evidence/xa-linux-normal-host/20261130_182032_4331ed4d
```
