# XA 写入器与独立宿主分离授权验收

对应[契约](../../mysql-rm-host-xa-privileges-contract.md)、[机器清单](../../mysql-rm-host-xa-privileges.json)及[部署说明](../../../../deploy/mysql/README_XA.md)。这是选定分离部署 profile 的真实宿主验证（V5_HOST），不代表全部 XA 状态、Java 源测试迁移或完整生产门禁完成。

```mermaid
flowchart LR
    W[第一阶段写入器] -->|指定业务表 CRUD · 协议 SELECT/INSERT| D[(MySQL)]
    H[独立 XA 宿主] -->|原生结束 · 窄控制列更新| D
    W -->|EXECUTE 固定过程| M[ACCOUNT LOCK 元数据定义者]
    H -->|EXECUTE 固定过程| M
    M -->|过程只读取当前触发器和双向外键| D
```

| 角色 | 业务表 | 协议表 | 额外能力 |
|---|---|---|---|
| 写入器 | 逐表 CRUD | 五表 SELECT/INSERT，无协议 UPDATE/DELETE | 所选 schema LOCK TABLES、固定过程 EXECUTE |
| 独立宿主 | 无 SELECT/DML | 五表 SELECT；原分支/guard INSERT；原分支 phase/completed、Prepare phase 的列级 UPDATE | 所选 schema LOCK TABLES、全局 XA_RECOVER_ADMIN、固定过程 EXECUTE |
| 锁定定义者 | 无业务 CRUD | 固定过程只返回约束标志与定义者授权 | schema TRIGGER、全局 REFERENCES、过程 EXECUTE，禁止登录 |

运行账号无 PROCESS/TRIGGER/REFERENCES、永久/临时 DDL、TC 服务表读取、协议身份改写或历史删除。两个运行角色仍有显式锁能力；宿主仍属于全局 XA 恢复管理信任域，见部署说明中的官方依据。不能把这些能力描述为 schema 内租户隔离。夹具额外的 TLS init_connect 观察过程 EXECUTE 没有进入生产模板。

## 合格现场

`20261130_190951_c2c10294`：Rust 1.99/1.85 GNU、原版 Java TC、数据库 TLS/X509 与测试 TC mTLS，八笔事务覆盖双方向正常结束、原 Pending 后宿主 SIGKILL、同日志新进程/新证书接管。生产者实际使用受限 `xa_tls_writer`，宿主为受限 `host_tls_one/two`；原身份、五表、原三分量、单次原生结束、CRC 日志、回调和物理终态经独立核验。

- 六份实际运行账号 SHOW GRANTS 与精确 profile 一致；170 条具名探针逐项校验实际账号、schema 和完整 SQL，154 次禁止操作被拒绝。
- 写入器无 XA_RECOVER_ADMIN 时收到 1401/XAE03。每版在自有空夹具临时授予该权限后 XA RECOVER 成功，撤销后再次拒绝，再核对完整 SHOW GRANTS；共两次正向因果对照、两次附加拒绝。因此实际权限拒绝总数为 156，不能把一般 1401 直接判为权限错误。
- 双版本各一项真实受限角色组件测试：合计六次业务 INSERT/UPDATE/DELETE 后本地 XA 回滚；三角色协议表隐藏触发器/跨库入站外键、业务隐藏约束及元数据过程撤权共十八次拒绝，恢复后绑定通过且业务零行。独立 MySQL 连接日志确认三角色实际调用固定元数据过程。
- 原有只读绑定/真实 MDL 取消矩阵继续双版本各两项通过。宿主客户端 SQL 按实际连接采集，除共享元数据过程名称外，没有 Undo/AT 表操作。
- 九十五项重算完整目录摘要后的证据削弱全部拒绝：授权二十一、TC mTLS 十六、数据库 TLS 十四、宿主十八、通用十四、连接关联/类型化结束十二。报告保留具体拒绝原因；不将此数量当作全部分支覆盖证明。

双 GNU 对受影响包的 all-targets 严格检查通过。生产 Rust/依赖/默认 AT 门禁未修改；新 Rust 逻辑只在测试夹具中选择账号。完整工作区与 Windows 事务本轮未重跑。

## 失败与观察器修复

三个先前现场均保留，合格事务数只计最终八笔：

1. `20261130_185300_b8441ec7`：用例仅预期常见授权错误码，遇到实际 XA_RECOVER 的 1401 后停止，零全局事务；随后补齐授权/撤权因果对照，没有放宽一般错误分类。
2. `20261130_185521_70eca2df`：原 profile 缺少 FOR UPDATE 所需额外锁权限，组件真实 1142，零全局事务。加入明确的 schema LOCK TABLES，保留原排他门闩，不增加协议列 UPDATE/DELETE。正向锁读通过，无 SELECT 的表仍拒绝锁定。
3. `20261130_185901_bf458314`：运行控制器完成八笔，但独立观察器不支持原 TC 单向 Undo 清理消息 111，核验未通过。该实际帧及固定 Java codec 源码用于补齐完整解析，十四项 Python 帧/边界测试通过；原库已有按资源模式分派的处理，未修改生产行为。最终现场重新完整运行，未再次出现 111；不把最终现场写成已动态复现该消息，也不将诊断八笔叠加为合格事务。

消息 111 保留在原帧/字节计数中，仅允许原 RM 通道、同资源、AT、当前 7 天、单向字段组合；不当作 XA Undo 授权，不忽略未知消息。新的宿主 SQL 采集补充核对没有执行 AT 清理。

## 清理和复核

四个现场分别清理 8、9、54、54 个自有容器，合计 125；每个容器先验证 owner/image，再删除，正确 owner 标签再次查询均为空。D 盘运行数据保留。公开证书、配置、原日志/帧/SQL、失败、原源码包与 catalog 均保留；生成私钥只在自有 D/E 目录。`audit/` 和 `diagnostics/` 为运行后材料，查询清单补充验证器与反例程序不冒充运行前输入。

```powershell
python -B tools/formal-source-junit/validate_xa_grant_probe_queries.py docs/phase-4/evidence/xa-linux-normal-host-privileges/20261130_190951_c2c10294
python -B tools/formal-source-junit/test_xa_maintenance_wire.py
python -B tools/delivery-audit/audit.py --check
```

全部 XA 状态/写入器与回调部署形态、运行中完整权限健康检查、独立主机交接、生产上线、证书生命周期/长期负载、原 TC 共享数据库故障、完整 Phase 4/WP05/WP07 及后续计划仍开放。
