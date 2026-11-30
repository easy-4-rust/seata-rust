# XA 数据库凭据轮换与原 Pending 接管

对应 [凭据轮换契约](../../mysql-rm-host-xa-credentials-contract.md)、V1 WP07、既有 XA 分离授权和权限健康契约。合格现场为 [20261130_203358_11c8d8db](20261130_203358_11c8d8db/result.json)。运维操作顺序见 [宿主凭据指南](../../../../examples/mysql_rm_host/README_XA_CREDENTIALS.md)。这是固定 MySQL profile 的 V5_HOST 增量证据，不代表全部源码对等或生产就绪。

## 实际结果

双 GNU Rust 1.99/1.85、原 Java TC、数据库 verifyIdentity/X509、TC mTLS 下八笔原事务完成：四笔正常回归，以及提交/回滚方向各两次原 Pending 强杀后接管。四个接管用例对两种独立宿主账号执行真实 RETAIN CURRENT PASSWORD 和 DISCARD OLD PASSWORD，逐次使用新建 CLI 会话认证。

共 48 次新建 TLS 认证：重叠期新旧凭据成功 16 次，退役后新凭据成功 8 次、旧凭据 1045 拒绝 8 次，夹具恢复后原凭据成功 8 次、轮换测试凭据拒绝 8 次。32 次成功均有 CURRENT_USER、同一 server_uuid/数据库和 TLSv1.3 记录。账号管理由自有数据库 root 操作，恢复宿主授权前后字节一致，未增加运行时管理权限。

故障用例故意提前退役旧密码，再以错误旧配置启动四个正常宿主进程。四者均在 database_connect 阶段退出 1，没有新增 TC 连接或改写原 Pending；原控制行仍 phase=0/completed=0，业务未可见，原 Prepared 保留。使用新凭据的正常替代宿主重开同一日志并完成原 XID/branch。该故障顺序验证错误部署恢复，不替代日常先确认消费者迁移、再退役旧密码的操作顺序，也不证明撤销已经认证的连接或口令热更新。

既有权限健康检查在新凭据下继续验证：十三项权限逐一撤销/恢复，每版真实取消与超时退休连接，四次运行期 phase 撤权时同 PID 503、原 TC 失败响应、状态保持，恢复授权后 200 和原分支完成。独立原帧、原生 XA 序列、TC 物理结果及日志校验仍通过。170 条原授权探测及 156 次权限拒绝、十八次隐藏约束/撤权拒绝及六次业务操作保持原范围。

十五项新增凭据削弱，以及既有 110 项权限/绑定/宿主/TLS/原始证据削弱均拒绝，正向现场修改前后通过。新增项包括沿用旧密码、伪造认证退出码/错误号、缺重叠验证、明文或错误凭据探测、缺退役/重置、扩大授权、错误失败阶段、TC 接触声明、原日志改变、状态提前推进及 Prepared 丢失。

## 复验与范围

```powershell
python -B tools/formal-source-junit/validate_linux_xa_credentials.py docs/phase-4/evidence/xa-linux-credentials/20261130_203358_11c8d8db
python -B tools/formal-source-junit/validate_xa_grant_probe_queries.py docs/phase-4/evidence/xa-linux-credentials/20261130_203358_11c8d8db
```

本轮没有修改生产 Rust 或依赖。十二个实际 GNU ELF 与上一轮 1667e499e 所用字节相同，1,373 个 Rust/Cargo 输入摘要相同；本轮重新运行真实联试，没有将旧现场当作新运行。完整 Rust 工作区、Windows 实际事务及本机 Rust 单元/Clippy 本轮未重跑。另实际执行十项全计划审计测试和十四项维护帧测试。

60 个自有容器按 owner/image 校验后移除，docker ps -a 按 owner 复查为零。报告、二进制复用及清理摘要、八组削弱结果和检查日志见 [补充验证记录](verification-20261130/catalog.json)，机器汇总见 [credentials.json](../../mysql-rm-host-xa-credentials.json)。补充报告不冒充运行前冻结输入。

尚未关闭：证书生命周期、复制传播、外部认证插件、长期负载及完整生产恢复验收；原 TC 数据库故障门禁、完整 WP05/WP07/Phase4 和 Phase5–7 均保持开放。默认 AT、实验性业务提交门禁及原 TC 重试职责不变。
