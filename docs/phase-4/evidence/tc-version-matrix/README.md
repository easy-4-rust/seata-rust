# 固定 Java TC 版本兼容矩阵

## GNU TCC 分离账号、数据库 TLS 与强杀恢复

对应 [原 2.5.0 安全增量契约](../../tc-250-gnu-tcc-security-contract.md)及[既有分离授权契约](../../mysql-rm-host-tcc-security-contract.md)。实际原版 TC 2.5.0、Rust 1.99/1.85 × delayed/immediate × commit/rollback × normal/recover，共十六笔原全局事务、三十二分支通过独立语义审计；八次实际 SIGKILL、八次正式 Pending 重开和十六次 Completed 重开保持原身份。458 条原帧、62 条原连接、102 份原版本标识、24 次上下文报告及 40 条持久版本均保留。

```mermaid
flowchart LR
    A["管理员建表 / 锁定定义者<br/>宽权限实际红色对照 / 窄模板"] --> B["Try 写入器 / X509 / 独立口令<br/>两个原 Try 与动态报告"]
    B --> C["RM 1 / X509 / VerifyIdentity<br/>原 TC 回调 / TLS1.3 实测"]
    C --> D["正常完成 / 已知原响应"]
    C --> E["真实业务行锁等待 / SIGKILL<br/>原 Pending 与未知 End"]
    E --> F["独立 RM 2 / X509 / TLS1.3<br/>原 TC 重试 / 原分支完成"]
    D --> G["Fence / 上下文 / SQL / 日志<br/>实际会话关闭与资源清理"]
    F --> G
```

[实际运行包](gnu-tcc-security-20261201_132921_76f60d8a/result.json)使用三个独立业务数据库账号：Try 写入器、第一 RM、恢复 RM 均 REQUIRE X509，另设独立 REQUIRE SSL 的 TC 账号。四个口令分别随机生成，证据仅保留脱敏值和 SHA-256 绑定；锁定 metadata 定义者复用原受限过程。MySQL 强制 secure transport 和 TLS1.3，业务 VerifyIdentity 加客户端证书，原 TC 通过独立信任库验证数据库身份。服务端私钥不挂载给业务进程，TC 仅接收数据库 CA 与信任库。

| 验收项 | 实际结果 |
|---|---:|
| 每工具链三个角色各 27 项权限探针 | 162 项，其中拒绝 108 项 |
| RM 口令用于 Try 写入器的真实认证拒绝 | 4 次 ERROR 1045 |
| 原宽权限可 UPDATE 上下文的红色对照 | 3 个角色均实际允许，再撤宽授权并应用窄模板 |
| 错根 / 错 SAN / 缺客户端证书 / 错误证书 / 错误口令 | 双工具链共 10 个数据库启动拒绝 |
| 独立 Docker 环境观察，仅保存实际口令摘要 | 50 个 actor，原始 inspect 输出不保留 |
| 正常路径已知 End / 恢复路径超时型未知 End | 各 8 次 |

权限探针逐项绑定实际 TLS MySQL 命令、stdout/stderr、真实账号及错误类别；SHOW GRANTS 精确匹配既有模板，RM 无写入器口令、不可新增/改写上下文，禁止改 Fence 身份与参数。三个角色均无 schema DDL、系统管理、TC 表读取或直接 InnoDB 字典权限。模板保留 schema LOCK TABLES 的可用性信任边界，对无 SELECT 权限的其他表实际拒绝锁定，不宣传完全没有显式表锁能力。

每条实际业务 DML 的 MySQL thread_id 都连接至独立服务器观察到的账号、TLS 版本和密码套件：INSERT 只属于 Try 写入器；正常终态属于 RM 1，恢复终态属于 RM 2，强杀前阻塞的原 DML 属于 RM 1 且不得提交。所有业务角色最终无活动会话；原 TC 的实际数据库会话使用独立账号与 TLS1.3。提交为 `(1,14),(2,18)`，回滚为空；Fence 原身份、上下文 revision/精确参数/校验和、原 TC 活跃表和原日志共同核验。

部署测试的生产者保留管理员连接用于建表与独立观察，实际业务 DML 按服务器连接 ID 核对为窄账号。正式 RM 进程只收到自身角色口令；生产应用进程仅交付业务凭据的完整部署验收仍保持开放。

十个拒绝场景均经过正式 `MySqlRmHost::start_tcc` API，返回 database_connect / exit_code=1 的诊断；断言测试进程成功退出 0。每次先证明同容器网络能到达 TC 观察端口，再证明没有 TC 联系、没有分支日志。

独立观察器从实际自有容器读取凭据，仅把变量名及摘要写入 D 盘观察记录，再追加公开证据；50 个 actor 的摘要与各角色绑定、实际容器身份分别核对。原控制器结束时的完整目录摘要另存归档，以证明追加观察记录未改写原始运行字节。三项证据写入前脱敏回归在旧写入函数下真实出现两项失败，新实现全部通过；实际随机口令及本轮私钥均经逐文件/解压内容检查确认未进入公开运行证据。

[独立归档](audit-gnu-tcc-security-20261201_132921_76f60d8a/independent-validation.json)已通过 447 项完整重算目录摘要反例及实际归档复验。四个进程各有独立完整副本，不共享可写测试目录，每项都运行完整检查器；反例覆盖原版本/帧/上下文、有效 CRC 日志、物理终态、实际账号/TLS、窄授权、拒绝阶段、进程/日志重开、口令与私钥误导出等。每份副本还原后及完整原始正例再次通过。

45 个检查器来源、原发布物、实际 ELF、GNU 编译器及标准库均固定。双工具链选定目标严格检查和三项脱敏回归通过，897 个生产 Rust/Cargo 文件相对 e61ed53f0 基线逐字节相同；完整工作区本轮未重跑。79 个自有容器全部移除，原控制器清理、独立环境观察器结束和最终独立 owner 查询均核对为空。公开运行包及归档再次检查实际随机口令和本轮私钥未导出。

复验需要保留的 D 盘执行产物、原发布物、工具链、私有测试材料及完整反例现场：

```powershell
python -B tools/formal-source-junit/verify_tc250_gnu_tcc_security_publication.py docs/phase-4/evidence/tc-version-matrix/audit-gnu-tcc-security-20261201_132921_76f60d8a --controls
```

本项未启用 TC 网络 mTLS，也未覆盖报告丢失/取消/明确拒绝、证书/口令轮换及其他 TC 版本的联合运行；完整安全门禁、版本矩阵、WP05/WP07/Phase4、生产门禁和 Phase5–7 保持开放。

## GNU XA 原生 Prepared 与三代正常宿主恢复

对应 [GNU XA 恢复契约](../../tc-250-gnu-xa-recovery-contract.md)。原始 TC 2.5.0、实际 GNU ELF、Rust 1.99/1.85 × commit/rollback 四组，共四笔原全局事务和四个原生 XA 分支。实际 Prepare 后关闭生产者 RM，保留原 TM；独立核对格式号 9752、完整 gtrid/bqual 长度及字节、不可见业务、原 TC 登记和无 AT 全局锁。

| GNU Rust | 方向 | 原帧 | 类型化 End | 捕获到的原 End 响应 |
|---|---|---:|---|---|
| 1.99 | commit | 36 | UnknownOutcome | 未捕获对应响应 |
| 1.99 | rollback | 37 | UnknownOutcome | 迟到 result=0 / error=18 / Finished(15) |
| 1.85 | commit | 34 | UnknownOutcome | 未捕获对应响应 |
| 1.85 | rollback | 38 | UnknownOutcome | 迟到 result=0 / error=0 / RollbackRetrying(5) |

[实际运行包](gnu-xa-recovery-20261201_130220_d23ac2f9/result.json)包含 145 条原帧、20 条原连接、20 份原 2.5.0 版本标识、五份第一宿主中断回调和四份第二宿主成功回调。原 Begin/Register/End 每笔各一次，没有 AT 阶段一报告；所有回调沿用原 XA 身份和方向。四次初始 End 都保留类型化未知结果及实际 TM 计数；两份迟到失败原字节均保留，error=0 不能覆盖 result=0 的失败前缀，Finished 或 Retry 状态也不能代替后续原回调与物理终态。

```mermaid
flowchart LR
    A["原生产者注册 / 原生 Prepare<br/>关闭生产者 RM / 业务不可见"] --> B["正常宿主 1 / 唯一 End<br/>Pending + 真实控制行等待"]
    B --> C["SIGKILL / 退出 137 / 非 OOM<br/>原 Prepared 和控制保持"]
    C --> D["正常宿主 2 正式重开 Pending<br/>释放 SQL gate / 原 TC 重试"]
    D --> E["同容器 / 同内核 PID 完成<br/>原生 XA 终结仅一次 / 干净退出"]
    E --> F["正常宿主 3 重开 Completed<br/>原日志字节保持 / 干净退出"]
```

四次第一宿主死亡均有实际 SIGKILL/wait/inspect 与 MySQL performance_schema 原控制行等待。旧 SQL 会话最终消亡，强杀时原 Prepared 仍在且业务不可见；第二宿主在 gate 释放前重开原 Pending。仅第二宿主执行一次原生 XA COMMIT 或 XA ROLLBACK；SQL 日志逐字节核对原 XID、命令顺序和唯一业务 INSERT。最终原控制、提交见证、准备证据、enrollment、guard、原 TC 活跃表和 Prepared 集合均与各方向一致。提交业务为 `(1,42)`，回滚为空。

正常宿主仅启用 xa，二进制和配置只读，原日志挂载可写；所有业务 actor 使用固定镜像、非 root、只读根、cap-drop ALL、no-new-privileges 和 PID/内存预算。三代宿主容器 ID/实际内核 PID 分别保留，不将容器内 PID=1 当作进程同一性，也不声称 Windows socket PID 映射。第二宿主原容器/内核 PID/启动时间保持至完成；第二、第三宿主均经 SIGTERM 干净退出 0。四次 Pending 和四次 Completed 由实际正常宿主正式重开，最终日志保留原 Pending 前缀及同一身份的 `[Pending,Completed]`，第三宿主未改变原字节。

[独立归档](audit-gnu-xa-recovery-20261201_130220_d23ac2f9/independent-validation.json)通过 112 项完整重算目录摘要反例及实际归档复验，还原完整正例再次通过。Prepared 格式/长度、原始回调/版本、类型化未知及计数、物理绑定/终态、有效 CRC 日志、第二进程替换、第三宿主失败、原生命令、隔离与实际 HTTP 指标分别设拒绝检查。31 个检查器来源、GNU 编译器和标准库固定；双版本四条目标严格检查通过，897 个生产 Rust/Cargo 文件与基线逐字节相同，完整工作区本轮未重跑。

首次发布的只读 Docker owner 查询 30 秒超时，原始失败记录单独保留；确认发布进程已退出且独立新查询为空后，只重试归档与反例复验，没有重跑四笔业务。十九个自有容器全部移除，最终独立实际 owner 查询为空。

复验需要保留的 D 盘执行产物、原发布物、工具链及完整反例现场：

```powershell
python -B tools/formal-source-junit/verify_tc250_gnu_xa_publication.py docs/phase-4/evidence/tc-version-matrix/audit-gnu-xa-recovery-20261201_130220_d23ac2f9 --controls
```

本轮数据库仍为 root 明文夹具。GNU AT/TCC/XA 的本组普通恢复基线已有各自证据，安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁和 Phase5–7 保持开放。

## GNU TCC 动态上下文与正常宿主强杀恢复

对应 [GNU TCC 恢复契约](../../tc-250-gnu-tcc-recovery-contract.md)。使用原版 TC 2.5.0 和实际 GNU ELF，Rust 1.99/1.85 × delayed/immediate × commit/rollback 八组共八笔原全局事务、十六个分支。独立核对 240 条原帧、34 条原连接、58 份原 2.5.0 标识、十二次上下文上报与二十条持久上下文版本；没有改写协议或注入回调。

| GNU Rust | 上报策略 | 方向 | 原事务 / 分支 | 原帧 | 原 End 的实际观察 |
|---|---|---|---:|---:|---|
| 1.99 | delayed | commit | 1 / 2 | 31 | 超时型 UnknownOutcome |
| 1.99 | delayed | rollback | 1 / 2 | 28 | 超时型 UnknownOutcome |
| 1.99 | immediate | commit | 1 / 2 | 30 | 超时型 UnknownOutcome |
| 1.99 | immediate | rollback | 1 / 2 | 30 | 超时型 UnknownOutcome |
| 1.85 | delayed | commit | 1 / 2 | 33 | 超时型 UnknownOutcome |
| 1.85 | delayed | rollback | 1 / 2 | 28 | 超时型 UnknownOutcome |
| 1.85 | immediate | commit | 1 / 2 | 30 | 超时型 UnknownOutcome |
| 1.85 | immediate | rollback | 1 / 2 | 30 | 超时型 UnknownOutcome |

[实际运行包](gnu-tcc-recovery-20261201_123244_8fa30d08/result.json)保存每组两个真实 Try、关闭生产者 RM 的 EOF、唯一原 End、第一宿主 Pending 和 performance_schema 业务行锁等待。随后实际 SIGKILL，退出 137、非 OOM；旧 SQL 会话消亡，未提交业务仍为 `(1,7),(2,7)`，Fence 仍为 Tried。第二宿主通过正式 `MySqlRmHost::start_tcc` 接管原日志；释放业务 gate 后，原 TC 重试同一分支，提交仅各写一次 `(1,14),(2,18)`，回滚仅各删除一次，原阻塞业务连接不得提交。

```mermaid
flowchart LR
    A["两个真实 Try<br/>保留原身份 / 动态报告"] --> B["关闭生产者 RM<br/>正常 TCC 宿主 1 接管"]
    B --> C["原 End / Pending<br/>确认真实业务行锁等待"]
    C --> D["SIGKILL / 退出 137<br/>正式重开原 Pending 副本"]
    D --> E["正常宿主 2 / 原 TC 重试<br/>Fence + 业务原子完成"]
    E --> F["同容器 / 同内核 PID<br/>干净关闭 / 监听关闭"]
    F --> G["独立 GNU 进程<br/>正式重开 Completed 副本"]
```

八份 Pending 和八份 Completed 副本均由独立 GNU Rust 进程通过正式 `FileBranchStore` 重开，分别核对八个已入日志 Pending 身份和十六个 Completed 身份，读取前后原字节保持。最终每分支日志为 Pending → Completed，原 Pending 前缀保留，Fence 原身份、上下文 revision、服务器 UUID 和 SHA-256 均与注册/报告精确匹配。带 Bearer 的原 HTTP 响应与派生指标逐字节相符。八次 End 均为真实超时未知结果，不能把它们改称同步提交/回滚成功。

首轮 [未合格现场](gnu-tcc-recovery-20261201_122729_dbc1d64b/failure.json)保留：生产者完成标记在慢 Docker 状态查询期间落盘并正常退出，旧观察器未再读标记而误报。新 TCC 观察器在确认终态后重读完整 JSON，仍拒绝缺失/损坏标记；三项回归先有一项因实际竞态失败、修复后全部通过。首轮没有完整合格组，不计入八笔验收；九个自有容器已全部清理。

双版本两个选定 GNU 目标严格检查通过。业务 actor 采用固定 Ubuntu 镜像、非 root、只读根、cap-drop ALL、no-new-privileges、PID/内存预算，使用同一 MySQL 网络空间；只读二进制和 D 盘自有运行目录可追溯。两代宿主容器 ID 和真实内核 PID 不同，各自容器内 PID 为 1；原连接以实际 EOF 和死亡切点区分，不声称使用 Windows 内核 socket PID 归属。测试夹具注册两个业务动作后调用正式宿主 API，生产依赖图仅启用 tcc，没有 experimental_changed_commit。数据库仍使用 root 明文夹具，未证明受限账户或 TLS 组合。

[独立归档](audit-gnu-tcc-recovery-20261201_123244_8fa30d08/independent-validation.json)已通过 207 项完整重算摘要反例及实际归档复验，完整正例在还原后再次通过；包括原始版本、精确小数报告、最新回调、有效 CRC 日志、Fence/上下文校验和、实际 DML、强杀与第二进程连续性、正式重开和指标等。33 个检查器来源及 GNU 工具链固定，897 个生产 Rust/Cargo 文件与基线逐字节相符。完整工作区本轮未重跑。首轮九个与合格运行四十五个自有容器均已移除，两个完整 owner 的独立实际查询为空。

复验需要保留的 D 盘执行产物、原发布物、工具链及反例现场：

```powershell
python -B tools/formal-source-junit/verify_tc250_gnu_tcc_publication.py docs/phase-4/evidence/tc-version-matrix/audit-gnu-tcc-recovery-20261201_123244_8fa30d08 --controls
```

GNU XA 恢复、安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁与 Phase5–7 保持开放。

## GNU AT 正常宿主强杀、改写拒绝与原分支恢复

对应 [GNU AT 恢复契约](../../tc-250-gnu-at-recovery-contract.md)。原始 TC 2.5.0、Rust 1.99/1.85 的 commit/rollback 四组共四笔原事务、四个原分支，实际 SIGKILL 后由同一第二正常宿主完成。161 条原帧、20 条原连接、20 份原始版本标识、19 份可重试拒绝及四份成功回调均已独立核对；五份第一宿主未完成回调与真实退出记录相符。

| GNU Rust | 方向 | 原 Undo 改写期间拒绝响应 | 恢复原字节后成功响应 | 唯一 End 的实际观察 |
|---|---|---:|---:|---|
| 1.99 | commit | 8 | 1 | 原 Committed(9) 成功响应 |
| 1.99 | rollback | 1 | 1 | 未知结果，未捕获对应 End 响应 |
| 1.85 | commit | 8 | 1 | 原 Committed(9) 成功响应 |
| 1.85 | rollback | 2 | 1 | 未知结果，未捕获对应 End 响应 |

[真实运行包](gnu-at-recovery-20261201_115757_40d7f0ff/result.json)保留原生 rbatis 阶段一、同事务 Undo/SHA、原 TC 分支与锁、实际控制行 SQL 等待、第一次退出 137、正式 Pending 重开和原帧。只改写 Undo 末尾一个空格，仍是原 Java 可读 JSON；第二宿主实际返回可重试失败，业务值仍为 11，原摘要及终态记录未推进。恢复精确原字节后，原 TC 自身重试原分支；第二容器 ID、内核 PID、启动时间不变，RestartCount 为零，Begin/Register/End 各一次。

```mermaid
flowchart LR
    A["原生 rbatis 同一 AT 事务<br/>业务 + 原 Undo + SHA-256"] --> B["原 TC 唯一 End<br/>正常宿主 1 持久 Pending"]
    B --> C["确认真实控制行等待<br/>实际 SIGKILL / 退出 137"]
    C --> D["正式重开原 Pending<br/>改写原 Undo 为合法 JSON"]
    D --> E["同一正常宿主 2<br/>摘要不符 / 原可重试拒绝"]
    E --> F["仅恢复原 Undo 字节<br/>原 TC 重试 / 原分支完成"]
    F --> G["SIGTERM / 干净退出 0<br/>监听关闭 / 正式重开 Completed"]
```

独立核对表明：commit 仅执行一次阶段一 UPDATE；rollback 除阶段一外仅执行一次原反向 UPDATE。原日志保留 Pending 前缀并追加 Completed，四次 Pending 和四次 Completed 均由实际 GNU 生产者通过正式 FileBranchStore 重开，核对完整原身份与状态。第二宿主经 SIGTERM 干净退出、监听实际拒绝连接、生产者断言通过；有效 Undo、原 TC 和锁最终清空。两次 rollback 的未知 End 保留原样，终态由实际成功回调、物理控制/业务与日志共同证明，不能只凭 Finished 推断。

[独立归档](audit-gnu-at-recovery-20261201_115757_40d7f0ff/independent-validation.json)保留四份原 Undo 的原始 Java 2.5.0 parser/重编码精确语义核验、70 项完整重算摘要反例及归档复验、四条双版本 GNU 目标严格检查。指标文件逐字节绑定实际带 Bearer 的 HTTP 响应；反例同时改写派生指标和原响应仍须因缺少真实拒绝而被拒绝。原版本、SIGKILL、同一第二进程、原/改写/恢复字节、有效 CRC 日志、正式重开、监听探测、隔离和终态分别设拒绝检查。

所有业务进程为实际 GNU ELF、非 root、只读根目录、cap-drop ALL、no-new-privileges、有界 PID/内存。宿主二进制与配置只读，只有日志业务挂载可写；生产者的输出及共享日志均绑定 D 盘现场。实际宿主和其数据库依赖图未启用 experimental_changed_commit，生产者按既有验收边界显式启用。十五个自有容器按完整 owner 独立复查为空。生产 Rust/Cargo 897 文件不变，完整工作区本轮未重跑。

复验（`--controls` 利用保留的 D 盘现场实际重构全部反例，需要原执行产物、依赖和日志）：

```powershell
python -B tools/formal-source-junit/verify_tc250_gnu_at_publication.py docs/phase-4/evidence/tc-version-matrix/audit-gnu-at-recovery-20261201_115757_40d7f0ff --controls
```

本增量仍使用回环明文和 root 数据库夹具，不关闭 GNU TCC/XA 恢复、安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁及 Phase5–7。

## GNU 正常兼容矩阵

对应 [GNU 矩阵契约](../../tc-250-gnu-matrix-contract.md)。Rust 1.99/1.85 的真实 x86_64-unknown-linux-gnu ELF 客户端，AT/原生 rbatis、TCC、XA × commit/rollback 共十二组、二十笔原全局事务与二十个原分支通过独立核对。942 条原帧、24 份原始 2.5.0 标识响应、二十个互不重复的原 XID/branch 均保留。每个 AT 组包含原生 rbatis 三种实体操作，原子 Undo/SHA、原 TC 锁及提交/补偿后的业务值分别由独立 SQL 核对；TCC 检查 Fence/业务原子终态，XA 检查原生 START/END/PREPARE/结束方向和未决集合。

| GNU Rust | AT/rbatis 事务 / 分支 | TCC 事务 / 分支 | XA 事务 / 分支 | 合计 |
|---|---:|---:|---:|---:|
| 1.99 | 6 / 6 | 2 / 2 | 2 / 2 | 10 / 10 |
| 1.85 | 6 / 6 | 2 / 2 | 2 / 2 | 10 / 10 |

[汇总证据](gnu-bundle-20261201_112057_3ee9327c/assembly.json)明确连接两份不可变来源：[七组合格部分](gnu-normal-20261201_111616_1baba05a/cases.json)为十三笔事务，[剩余五组](gnu-remainder-20261201_112057_3ee9327c/cases.json)为七笔事务。完整来源包、各自的源码/编译器/镜像/容器、命令、SQL、原帧、目录摘要和失败记录全部保留；选中案例另作逐字节相等副本供 Java oracle 读取。汇总状态为 assembled，不能冒充单次执行；`runtime_transactions_repeated=false` 表示汇总动作不发起新事务，也表示补齐没有重跑那七个成功组，不表示排查历史中只有二十笔事务。

```mermaid
flowchart LR
    A["真实 GNU ELF<br/>Rust 1.99 / 1.85"] --> B["原 TC 2.5.0<br/>原旧入口 / 只读依赖"]
    B --> C["第一来源合格部分<br/>7 组 / 13 事务"]
    C --> D["共享文件 JSON 尚未写完<br/>保留失败和成功组"]
    D --> E["只补剩余 5 组<br/>7 事务 / 不重发成功业务"]
    C --> F["原字节汇总<br/>12 组 / 20 个唯一原分支"]
    E --> F
    F --> G["独立 SQL / 原帧 / 日志<br/>原 Java Undo / 反例复验"]
```

最初 [路径限制失败现场](gnu-normal-20261201_110956_33d1633d/failure.json)已完成两个 AT 组共六笔事务，随后 TCC 测试夹具仍按 Windows D/E 判断路径而拒绝。它们不重复计入最终二十笔。TCC 夹具现仅对 Linux 接受精确的 `/seata-owned-runtime/xa`，Windows 原 D/E 条件保持；两版 Windows 路径单测各两项、两版 GNU 容器路径单测各两项通过，补跑时另复验 1.85 两项。第二来源的未合格第八组则保留 JSON 读取时序失败。新观察器等待完整 JSON；两个回归测试覆盖写入未完成及永久非法输入，原物理 AT 断言体逐字节等价核对，仅改变交接读取时机。

所有六个实际客户端均核对 ELF64、小端、内嵌 Rust release 和原编译输出；1.99 使用既有 stable 别名，实际 release 明确为 1.99.0。两个 ELF 准入测试拒绝宿主格式、错误位宽/端序及版本。既有 linker、编译器及 GNU 标准库来源/摘要另存，未安装或升级工具链。业务客户端实际为非 root、只读根目录、cap-drop ALL、no-new-privileges、有界 PID/内存；唯一可写挂载来自 D 盘现场，数据库使用容器内实际 3306 资源绑定及既有步长 7/偏移 3 夹具配置。

[独立归档](audit-gnu-bundle-20261201_112057_3ee9327c/independent-validation.json)保留原始 Java 2.5.0 parser 对十二份原 Undo 的读取/重编码及精确数值语义核验，额外客户端 JAR 仅用于 oracle。60 项完整双来源证据反例和归档复验覆盖平台/构建、原版本、身份、Undo、Fence、XA 方向、隔离与清理。两份选中来源运行共有 22 个容器（包括路径单测及其中失败组），加上最初失败轮次共 28 个；三组完整 owner 独立复查为空。

复验（`--controls` 利用保留的 D 盘差分实际重构完整双来源反例，需要原执行产物、依赖及现场）：

```powershell
python -B tools/formal-source-junit/verify_tc250_gnu_publication.py docs/phase-4/evidence/tc-version-matrix/audit-gnu-bundle-20261201_112057_3ee9327c --controls
```

四条 GNU 客户端目标及两条 Windows 夹具目标严格检查通过。生产 Rust/Cargo 897 文件保持原字节，变更集中在控制器、检查器和 TCC 测试夹具；完整工作区本轮未重跑。历史证据对应其原提交与源码快照，新增夹具逻辑不改写旧现场。GNU 恢复、安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁及 Phase5–7 继续开放。

## Windows XA 正常宿主接管

对应 [XA 恢复契约](../../tc-250-xa-recovery-contract.md)。Rust 1.99/1.85 × commit/rollback 四组共四笔原全局事务、四个原 XA 分支；四次真实强杀、四次 Pending 接管和四次 Completed 再次重开通过独立核对。139 条原帧、20 条 Windows 内核归属连接、20 份原 2.5.0 标识响应及四次原生 XA 结束命令均保留并核验。

| Rust | 方向 | 合格事务 / 分支 | 应用层唯一 End 结果 | 后来捕获的原 End 响应 |
|---|---|---:|---|---|
| 1.99 | commit | 1 / 1 | UnknownOutcome | 未捕获 |
| 1.99 | rollback | 1 / 1 | UnknownOutcome | FailedStore(18)，Finished(15) |
| 1.85 | commit | 1 / 1 | UnknownOutcome | FailedStore(18)，Finished(15) |
| 1.85 | rollback | 1 / 1 | UnknownOutcome | FailedStore(18)，Finished(15) |

三份迟到响应的消息均报告 `updateGlobalSessionStatus failed`。这些原始失败作为 2.5.0 本夹具中的限制保留，不能写成同步 End 成功；四份正式 TM 结果和未知计数保持原状。后续完成证据来自原 TC 针对同一 XID/branch 的成功回调、精确原生结束方向/命令、完整物理协议表及业务状态，不从 Finished 或缺行推断成功。

```mermaid
flowchart LR
    A["原生产者真实 Prepare<br/>独立核对原生 XID 四列"] --> B["关闭生产者 RM<br/>保留原 TM 与 Prepared"]
    B --> C["第一正常宿主持久 Pending<br/>原控制行真实 SQL 等待"]
    C --> D["实际强杀宿主<br/>Prepared 仍在 / 业务不可见"]
    D --> E["第二正常宿主重开 Pending<br/>释放 gate / 原 TC 重试"]
    E --> F["原生 COMMIT 或 ROLLBACK 一次<br/>物理控制、证据、见证核对"]
    F --> G["第二宿主干净关闭<br/>第三宿主重开 Completed 并关闭"]
```

[合格运行包](xa-recovery-20261201_104746_e5d66dea/result.json)包含原身份、格式号 9752、gtrid/bqual 字节长度及完整字节、原 TC 登记、实际行锁等待、旧会话退役、原生 SQL、三代宿主事件、指标和原日志。第一宿主日志在强杀结束后读取，第二宿主干净退出后核对 Pending 前缀和 Completed 记录，第三宿主干净退出后核对重开未改原字节；不绕过 Windows 独占锁。生产者原恢复日志仅有头部，未替正常宿主处理回调。实际 SQL 只有一次原业务 INSERT，XA START/END/PREPARE 各一次，所选方向结束一次，无剩余 Prepared。

[首次失败现场](xa-recovery-20261201_104547_a889e864/failure.json)已经执行一个实际 Prepare，随后控制器在宿主存活时读取独占日志被拒绝；它未计入合格四组，失败日志和两个容器清理记录保留。仅修正控制器取证时机后执行新的完整四组，未修改生产代码、独占锁、原服务端或方向断言。

[独立汇总](audit-xa-recovery-20261201_104746_e5d66dea/independent-validation.json)及[100 项完整证据反例](audit-xa-recovery-20261201_104746_e5d66dea/counterexamples.json)保留完整包实例化、重算目录摘要、逐项拒绝和还原正例结果；归档阶段再次执行全部反例。独立 owner 查询确认两个运行容器均已清理。

复验（`--controls` 会利用保留的 D 盘差分实际重构全部反例，需要原执行产物、原服务端依赖及现场）：

```powershell
python -B tools/formal-source-junit/verify_tc250_xa_publication.py docs/phase-4/evidence/tc-version-matrix/audit-xa-recovery-20261201_104746_e5d66dea --controls
```

宿主与原生产者在两个 Rust 版本的四条目标严格检查通过，三个原生身份测试通过。生产 Rust/Cargo 897 文件保持原字节，完整工作区本轮未重跑。本增量仍限 Windows、回环明文及 root 数据库夹具；GNU、安全/故障组合、完整 TC 版本矩阵、WP05/WP07/Phase4、生产门禁及 Phase5–7 继续开放。

## Windows TCC 正常宿主接管

对应 [TCC 恢复契约](../../tc-250-tcc-recovery-contract.md)。Rust 1.99/1.85 × delayed/immediate × commit/rollback 八组，共八笔全局事务、十六个原分支；八次真实强杀后，同一日志由第二正常宿主接管，原 TC 自行重试完成。独立核对十二次上下文报告、二十条持久上下文版本、232 条原始帧、32 条内核归属连接及 56 份原始 2.5.0 标识响应。

八次唯一 End 调用均实际返回超时型 `UnknownOutcome`，没有捕获同步成功响应。完成证据来自原 TC 后续针对同一 XID/branch 的成功回调、实际 Fence 终态、实际业务值与原 TC 活跃记录清空。每个阶段一生产者已关闭 RM，Begin/Register/End 不重发。

```mermaid
flowchart LR
    A["两个原 Try 提交<br/>静态动作 + 动态报告"] --> B["原 TC 唯一 End<br/>超时型 UnknownOutcome"]
    B --> C["宿主持久 Pending<br/>真实业务行锁等待"]
    C --> D["实际强杀并确认<br/>旧 SQL 会话退役"]
    D --> E["第二宿主重开原日志<br/>原 TC 重试两个原分支"]
    E --> F["Fence / 业务终态<br/>Completed 正式重开"]
```

动态回调原帧必须携带最新报告内容；资源管理器校验最新上下文后，将身份恢复为原注册身份用于 Fence 和恢复日志。Pending 与 Completed 各八次正式 Rust FileBranchStore 重开，分别核对八个、十六个完整分支身份，重开前后原日志字节不变。被强杀的八个 SQL 会话各有一次已发出但未提交的业务 DML；实际业务仍为 Try 值。恢复后存活会话各动作执行一次终态 DML，不能把一般查询日志中的全部 DML 尝试当成已提交写入。

[运行包](tcc-recovery-20261201_100159_d7933f50/result.json)保留真实命令、源码、构建产物映射、原帧、SQL、配置及日志。首次 [失败现场](tcc-recovery-20261201_095950_5bb58df1/commands.json)因夹具 application_id 超过原 2.5.0 的 VARCHAR(32) 被 Begin 明确拒绝，计零笔成功事务；原服务端、原表结构和断言均未放宽。夹具改为短名称后，两项名称测试及实际八组运行通过。重开辅助测试每个 Rust 版本两项通过，并各实际运行八次忽略的现场重开测试。

[独立汇总](audit-tcc-recovery-20261201_100159_d7933f50/independent-validation.json)与[167 项完整证据反例](audit-tcc-recovery-20261201_100159_d7933f50/counterexamples.json)覆盖全部八组的重算摘要原帧、原版本、最新报告/回调、物理上下文校验和/版本/引擎 UUID、实际等待/强杀、有效 CRC 日志、正式重开产物及实际 SQL。反例以完整包实例化并逐项拒绝，还原后的完整副本通过；归档阶段再次执行全部反例。两版目标 Clippy 使用 `-D warnings` 通过。两个运行容器按完整 owner 标签独立复查为空。

复验（`--controls` 会在保留的 D 盘现场实际重构全部反例，需要原执行产物与依赖）：

```powershell
python -B tools/formal-source-junit/verify_tc250_tcc_publication.py docs/phase-4/evidence/tc-version-matrix/audit-tcc-recovery-20261201_100159_d7933f50 --controls
```

本增量使用 Windows、回环明文及 root 数据库夹具。生产 Rust/Cargo 897 文件不变，完整工作区本轮未重跑。历史证据的源码快照对应各自提交，不以新增测试后的当前文件清单替换历史清单。XA 的 2.5.0 恢复、GNU、安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁及 Phase5–7 继续开放。

## Windows AT 正常宿主强杀与原分支恢复

对应 [宿主恢复契约](../../tc-250-host-recovery-contract.md)。原始 TC 2.5.0 上的双 Rust 提交/回滚共四笔恢复通过独立核验：四次实际强杀、四次正式存储 Pending 重开、同一第二宿主上的十份可重试拒绝和四份成功响应，以及四次 Completed 重开。20 条连接由 Windows 内核 `GetExtendedTcpTable` 绑定到实际生产者及两代宿主 PID，118 条原始协议帧逐一核对，20 份标识响应均声明原始 `2.5.0`。

| Windows Rust | 方向 | 全局事务 / 分支 | 改写 Undo 后原拒绝响应 | 恢复原字节后成功响应 |
|---|---|---:|---:|---:|
| 1.99 | commit | 1 / 1 | 4 | 1 |
| 1.99 | rollback | 1 / 1 | 1 | 1 |
| 1.85 | commit | 1 / 1 | 4 | 1 |
| 1.85 | rollback | 1 / 1 | 1 | 1 |

```mermaid
flowchart LR
    A["原生 rbatis 同一 AT 事务<br/>持久 Undo 与 SHA-256"] --> B["原 TC 唯一 End"]
    B --> C["正常宿主 1 持久 Pending"]
    C --> D["确认存活后实际强杀"]
    D --> E["正常宿主 2 重开原 Pending<br/>拒绝合法 JSON 的改写 Undo"]
    E --> F["恢复精确原字节"]
    F --> G["同一宿主 2 / 原分支完成"]
    G --> H["干净退出并重开正式存储<br/>Completed"]
```

[实际恢复包](host-recovery-20261201_092447_0d820f65/result.json)、[独立汇总](audit-host-recovery-20261201_092447_0d820f65/independent-validation.json)及[34 项反例](audit-host-recovery-20261201_092447_0d820f65/counterexamples.json)保留原字节、实际 SQL、指标、内核连接归属、宿主事件、CRC 日志和执行命令。被改写的 Undo 只增加空格，仍为合法 JSON；第二宿主实际返回可重试失败，业务值与终态记录未推进。精确恢复后由同一 PID 完成原 XID/branch；Begin、Register、End 各一次，回调重试由原 TC 发起。日志从原 Pending 前缀追加 Completed，清理后正式存储重开再次确认。

四份原 Undo 经原始 Java 2.5.0 parser 读取、重编码及精确数值语义核验。原服务端、驱动、旧版启动入口和只读类路径保持；三个额外客户端 JAR 仅用于独立 oracle。宿主使用正常功能构建，生产者显式启用已有阶段一验收特性。双版本正常宿主与生产者目标的严格检查、七项清理/回调分类测试通过；34 项完整证据篡改反例生成并重新复验通过。897 个生产 Rust/Cargo 文件保持原字节，完整工作区本轮未重跑。两个自有容器按完整 owner 标签独立复查为空。

复验（增加 `--controls` 实际重构并复验 34 项反例；原执行产物与保留差分位于本机 D 盘）：

```powershell
python -B tools/formal-source-junit/verify_tc250_recovery_publication.py docs/phase-4/evidence/tc-version-matrix/audit-host-recovery-20261201_092447_0d820f65 --controls
```

本项范围为 Windows、显式回环明文和 root 数据库夹具。TCC/XA 的 2.5.0 宿主恢复、GNU、安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁和 Phase5–7 继续开放。

## Windows 正常事务基线

对应 [2.5.0 运行契约](../../tc-250-runtime-matrix-contract.md) 与 WP07。原始 Java TC **2.5.0 的 Windows 正常事务基线**已通过独立核验；完整宿主恢复（含 TCC/XA）、GNU、安全组合和完整版本矩阵继续开放。

| Windows Rust | AT / 原生 rbatis CRUD | TCC | XA | 全局事务 / 分支 |
|---|---:|---:|---:|---:|
| 1.99 | 6 | 2 | 2 | 10 / 10 |
| 1.85 | 6 | 2 | 2 | 10 / 10 |

每种模式均包含 commit/rollback。AT 每方向使用统一客户端执行三个原生 rbatis 实体操作，显式启用现有 `experimental_changed_commit` 验收特性；业务值、全局锁、同事务 Undo/SHA 和原持久终态逐笔核对。TCC 核对原动作上下文、同库 Fence/业务；XA 核对实际 START/END/PREPARE/COMMIT 或 ROLLBACK、原身份、持久控制和空未决集合。20 个分支的日志均为原身份 Pending→Completed。

[实际运行包](runtime-20261201_085326_e88c6743/result.json)、[独立汇总](audit-runtime-20261201_085326_e88c6743/independent-validation.json)和[反例证明](audit-runtime-20261201_085326_e88c6743/counterexamples.json)保留 12 个运行组、20 笔全局事务、676 条原生帧和 24 份成功标识响应；响应中的服务器版本均为原始 `2.5.0`。29 项完整反例在实际重算目录摘要后被拒绝，并从保留的字节差分重新复验，覆盖每个运行组的回调身份、实际版本、入口/依赖挂载、Undo/SHA、物理终态、原生 XA PREPARE 和有效 CRC 的未完成日志。

12 份 AT Undo 通过原始 Java 2.5.0 parser 的读取和语义重编码。额外三个客户端 JAR 仅用于独立 Java oracle；源码包共 219 个 Java 文件与固定官方源包逐字节一致，Maven Central 校验响应和固定 SHA-256 随[依赖证明](audit-runtime-20261201_085326_e88c6743/java-client-dependencies.json)保留。服务器仍只读挂载原始分发包的 223 个文件、212 个依赖 JAR及固定驱动，使用原始旧版 PropertiesLauncher，无 overlay。发布审计以精确小数解析复核重编码结果，保留大整数、小数末位、SQL 类型和字节数组语义。

两版三个实际客户端测试目标的严格 Clippy 检查通过，9 项 Python 检查器测试通过；897 个生产 Rust/Cargo 文件保持原字节。本轮未重跑完整工作区。完整 owner 标签查询确认两个自有容器已移除。首轮[夹具失败现场](runtime-20261201_085045_6ca52059/failure.json)保留：缺少既有自增步长 7/偏移 3 导致生成键 100/101 不一致，在分支登记前失败；修正夹具后完成本次运行，失败尝试不计入 20 笔通过。原始运行包仍保留执行时“等待独立验证”的阶段字段，最终状态以独立汇总为准。

发布包复验（`--controls` 会实际还原并重验全部 29 项反例）：

```powershell
python -B tools/formal-source-junit/verify_tc250_publication.py docs/phase-4/evidence/tc-version-matrix/audit-runtime-20261201_085326_e88c6743 --controls
```

夹具使用 root 数据库账号和显式回环明文；本轮仅关闭上述 Windows 正常路径增量。2.5.0 的 TCC/XA 恢复、GNU、TLS/权限/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁和 Phase5–7 保持开放。

# 原始 2.5.0 发布物准备记录

以下保留准备阶段的独立记录。准备包只包含原始发布物固定，其新增运行事务数为 **0**；后续实际事务记录在上方的新运行包中。

来源为 [Apache 2.5.0 官方归档](https://archive.apache.org/dist/incubator/seata/2.5.0/)与[官方发布标签](https://github.com/apache/incubator-seata/releases/tag/v2.5.0)。标签对象固定为 `e8a402b6d77196581713d2df49524073b3ef0cfe`，提交为 `989db47c77fcfdc60879821962be619ecbe6b70a`，根树为 `28033ea3b5697dddb4e8e98b127830d938fa4af3`。

- 源包与二进制包均核对固定的官方 SHA-512，归档保存在独立 D 盘目录。
- 重算全部 2121 个 Git 目录对象；源包的 3575 个文件与固定提交的 Git blob 全量一致，无缺失、额外文件或差异。
- 按原字节暂存服务端 223 个文件，包含 212 个依赖 JAR；原始 Manifest 和旧版 `org.springframework.boot.loader.PropertiesLauncher` 保持。分发包没有 MySQL JDBC 驱动，接入时须显式绑定已有固定驱动及其摘要。
- 九项完整反例重新生成目录摘要后均被拒绝，包括改写固定摘要、Git blob 映射、缺失源码、虚报事务/签名验收、改写 Manifest、错误入口、遗漏 JAR，以及实际改写暂存服务端 JAR。原始发布物不受反例修改。

[原始准备包](preparation-20261201/preparation.json)、[源文件对照](preparation-20261201/source-git-comparison.json)、[运行文件清单](preparation-20261201/runtime-profile.json)与[独立验收](audit-preparation-20261201/independent-validation.json)分别保存发布物、Git、文件和检查器证据。标签对象未签名，GitHub 提交元数据报告提交验证通过；本次未执行本地签名验证或可重现构建。

复验：

```powershell
python -B tools/formal-source-junit/audit_tc_250_preparation.py docs/phase-4/evidence/tc-version-matrix/audit-preparation-20261201 --recheck-controls
```

正常提交/补偿现已有上述 Windows 双版本现场。2.5.0 的其余正常宿主恢复、GNU 与安全组合，以及与既有 `cba73e1` 原 TC 现场的完整组合验收继续推进。该准备项及本次正常基线均不关闭完整版本兼容性、WP07、生产门禁或其余全计划。
