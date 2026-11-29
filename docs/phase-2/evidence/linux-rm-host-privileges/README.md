# Linux 隔离、分离数据库授权与撤权恢复

对应 [Linux 联合契约](../../linux-rm-host-privileges-contract.md)，授权事实源继续使用 [既有权限契约](../../../phase-1/mysql-rm-host-privileges-contract.md) 和 deploy/mysql 的三个模板。本轮只扩展运行器和核验器，生产 Rust、依赖锁、Java Undo 和默认实验提交门槛未改。

最终现场：[Rust 1.99](20261130_053235_7c1a0420/result.json)、[Rust 1.85](20261130_053358_c4110198/result.json)。每版使用 Linux rbatis 阶段一写入器、正常 RM 宿主、原 Java TC 及 MySQL 实际完成提交、回滚各一笔，共四笔原全局事务。

## 实际权限与执行

写入器使用 host_tls_writer，首宿主/次宿主分别使用 host_tls_one/two；实际 TLS 1.3/X509 会话和 cipher 已记录。逐表/逐列 SHOW GRANTS 精确符合既有模板，没有 ALL/PROCESS、永久 DDL、GRANT OPTION、运行账号 TRIGGER/REFERENCES。元数据过程由锁定登录的 host_metadata 定义。初始化 TLS 会话观察所需的额外 EXECUTE 明确只属于夹具。

每版先用原宽权限身份执行无害绑定 UPDATE，确认成功；再撤销宽权限并应用同一模板。三个运行账号分别真实 TLS 登录、读取绑定后，执行 50 项权限拒绝，双版合计 **100 次**。覆盖永久 DDL、账号/授权/全局配置、系统字典、绑定写入、Undo 改写、历史删除，以及宿主摘要/见证/提交尝试表访问。返回实际权限错误，没有以连接失败冒充权限拒绝。受限原生 CRUD、读自己的未提交数据、独立会话不可见及回滚，隐藏触发器/跨 schema 入站外键拒绝均由原生产者实际执行。

正常宿主同时满足既有 OS 隔离：八个实例实际 UID/GID 65532、CapEff/CapPrm/CapBnd=0、NoNewPrivs=1、只读根和配置/证书挂载，仅独立日志目录可写；合计 32 次受限写拒绝、8 次日志创建/同步/删除探针通过。部署控制器显式交接日志所有权，运行宿主不获取管理权限。

## 原分支恢复与撤权

每笔事务均保留 Pending 后真实 SIGKILL 137、第二宿主使用续期证书重开原日志、合法 JSON Undo 改写拒绝。恢复原字节前撤销次宿主 undo_log DELETE；原字节恢复后，正式控制失败计数继续增长，performance_schema 记录该身份实际 MySQL 1142/42000/0 rows。业务仍为阶段一值 11，原 Undo 字节/SHA 保持，控制终态未推进、Pending 保留。回滚方向同样证明补偿不能在 Undo 删除失败时部分提交。

第二宿主全程保持同一内核 PID。独立核验原始 HTTP 响应确认权限失败后 readiness 503、liveness 200，恢复相同 DELETE 权限后出现更晚的 readiness 200；同进程、同 XID/BranchId 收敛。1.99 提交/回滚共记录 17/3 次失败回调，1.85 为 17/4 次，随后各一次成功。每版各两次 SIGTERM 0、连接释放、原 Java Undo parser 两例及日志前缀保留通过。

TC mTLS 仍由受控 Linux 测试侧车终止，不代表原 TC 原生 TLS 或生产侧车发布。每版各 10 个认证会话、65 次连接拒绝；五种 TC 身份和五种数据库身份拒绝继续通过。

## 独立核验与复验

各现场 audit/independent-validation.json 验证真实镜像/PID、原 TC 帧、数据库、精确授权、实际权限错误、原始 HTTP 顺序、OS 权限及相同分支结果。catalog_sha256 为添加最终审计前的输入摘要，封存摘要见 [索引](audit/final-catalogs.json)。

[九项证据反例](audit/negative-controls.json)均先验证独立 D 盘副本通过，再篡改并重算 catalog：增加 PROCESS、权限探针成功、解锁定义者、替换 PID、终态提前推进、改变原 Undo、缺少失败回调增长、错误 readiness、恢复授权缺项。全部拒绝；不是新增九个真实数据库故障用例。

沿用上一轮精确同源 ELF 和构建输入，未改 Rust 源码。Windows transport 各 9 passed / 5 ignored 与严格检查仅复用既有一次实际执行，shared-windows-checks.json 记录来源；没有宣称重跑全工作区或本轮新增 Clippy 执行。Rust 1.85 GNU 标准库继续使用 E 盘隔离、固定摘要输入。

```powershell
python -B tools/formal-source-junit/validate_linux_rm_host_privileges.py docs/phase-2/evidence/linux-rm-host-privileges/20261130_053235_7c1a0420
python -B tools/formal-source-junit/validate_linux_rm_host_privileges.py docs/phase-2/evidence/linux-rm-host-privileges/20261130_053358_c4110198
python -B tools/formal-source-junit/linux_rm_host_recovery.py --least-privilege --isolated-host --tc-mtls --database-tls --version 1.85 --build-json <三目标构建.jsonl> --build-log <构建.log>
```

所有本次容器已移除，开发与私钥仅落 D/E。本项关闭选定 Linux OS/数据库分离权限组合的缺口；所有写入器强制准入、独立主机/systemd、生产容量/长期负载、完整证书生命周期及完整 WP05–07/Phase 5–7 仍开放，不把运行账号具有业务 DML 权限误称为强制所有外部写入器经过 TC。
