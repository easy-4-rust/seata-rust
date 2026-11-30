# 正常 XA 宿主 TC mTLS 组合联试

对应[契约](../../mysql-rm-host-xa-tc-mtls-contract.md)与[机器清单](../../mysql-rm-host-xa-tc-mtls.json)。本轮是实际宿主边界验证（V5_HOST），使用已有测试 TLS 终止侧车；不代表原 Java TC 原生 TLS 或生产网关部署完成。

```mermaid
flowchart LR
    P[GNU 生产者 TM/RM] -->|mTLS 1.3| S[Rust 测试 TLS 侧车]
    H[GNU 正常 XA 宿主] -->|mTLS 1.3| S
    S -->|同网络空间回环 127.0.0.1:8091| T[原 Java TC · 未改 JAR]
    P -->|数据库身份 TLS| D[(MySQL TLS 1.3)]
    H -->|数据库 TLS · 宿主账户 REQUIRE X509| D
    T -->|JDBC VERIFY_IDENTITY| D
```

原 TC 明文端口没有发布。侧车只记录及转发原字节，双版本实际 ELF、进程、只读证书挂载、UID/GID、capabilities、网络空间和正常退出均记录。

## 已执行

- `20261130_183314_4be491b6`：Rust 1.99/1.85 GNU 生产者、正常宿主、侧车，原版 Java TC、实际 MySQL，共八笔事务。每版覆盖正常提交/回滚及原 Pending 后 SIGKILL、同日志替换实例接管的提交/回滚；数据库 TLS/X509 同时启用。
- 原生产者 RM 先关闭，宿主接收原回调；新宿主使用另一张获准客户端证书。二十八条接受连接实际 TLS1.3、证书摘要、原帧摘要、上行/下行字节计数和 closed 事件联合核验通过，四次新证书登记关联原 Pending 和同一分支。八个侧车正常退出，active_handlers 为零。
- 每版错误 SAN、错误 CA、错误客户端 CA、同 CA 未授权证书四项真实宿主拒绝，另有每版无客户端证书的真实探针。十项逻辑场景导致一百三十条拒绝连接，全部没有 connected/wire 或原生字节。四项宿主错误均为固定 client_start，清理成功，分支日志只有原空头部；无证书与同 CA 未授权身份由不同实际拒绝原因核对。连接重试次数不计为额外测试用例。
- 原三分量 XA、014–018 五表、原 TC 资源登记/回调、单次原生终结、原业务终态、类型化 End 及 CRC 日志继续通过独立核验。双版本各两项绑定/真实 MDL 取消测试继续通过。
- [同源数据库 TLS 回归](../xa-linux-normal-host-database-tls/20261130_183415_5855f99a)另八笔通过，关闭 TC mTLS 后保留原路径与取消矩阵；两个现场另有二十项数据库身份/凭据拒绝。
- 七十四项重算完整目录摘要的证据削弱拒绝：TC mTLS 十六、数据库 TLS 十四、宿主十八、通用十四、连接关联/类型化结束十二。报告保留具体拒绝原因，包括运行源文件绑定拒绝，不将其当作所有校验分支的覆盖率证明。

两版 GNU 对 seata-db-mysql/seata-mysql-rm-host 的 all-targets 严格检查通过；侧车分别实际编译并运行。第一次构建脚本提前 exit 导致 sidecar manifest 不存在，`20261130_183229_6af30d14` 保留零事务、零容器的启动前失败，不计入合格现场。修正脚本后单独执行两个实际侧车构建，再运行上述合格包。命令和原始日志在 `audit/`。

生产 Rust、依赖、默认 AT 和提交门禁未修改。完整工作区、Windows 事务本轮未重跑；没有声称完整 Java 源测试迁移完成。

## 保留材料与剩余范围

运行包保留原 TC JAR/源码 pin、公开证书、原配置、实际命令/进程/挂载、数据库观察、TLS 原事件和原协议帧；生成私钥/truststore 仅留 E 盘自有运行目录。`audit/` 为运行后材料，控制器副本和反例报告不冒充运行前输入。合格主现场五十二个、回归三十四个自有容器均验证 owner/image 后删除，正确 owner 标签复查为空；启动前失败 owner 也为空。数据目录保留。

原 Java TC JAR 未修改，没有启用重试 overlay；共享数据库故障仍保持先前已复现的失败门禁。原生 Java TC TLS、生产网关部署、证书撤销/长期轮换、最小数据库授权、长期负载、完整 Phase 4/WP07/WP05 和后续全计划继续开放。

## 复核

```powershell
python -B tools/formal-source-junit/validate_linux_xa_tc_mtls.py docs/phase-4/evidence/xa-linux-normal-host-tc-mtls/20261130_183314_4be491b6
python -B tools/formal-source-junit/validate_linux_xa_database_tls.py docs/phase-4/evidence/xa-linux-normal-host-database-tls/20261130_183415_5855f99a
python -B tools/delivery-audit/audit.py --check
```
