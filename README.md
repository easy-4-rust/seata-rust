# Seata-Rust

[原始 TC 2.5.0 GNU TCC 分离授权与数据库 TLS](docs/phase-4/evidence/tc-version-matrix/README.md)：双版本、delayed/immediate、正常/强杀恢复的十六笔事务和三十二分支通过独立语义核验；162 项权限探针、108 项拒绝、4 次交叉口令拒绝、10 个启动拒绝与 50 个实际环境口令摘要均核对。458 条原帧、24 次报告及 40 条持久上下文版本保留；447 项完整反例及归档复验、三项脱敏回归和双版本严格检查通过，897 个生产文件不变。TC 网络 mTLS、故障/轮换组合和全计划保持开放。

[原始 TC 2.5.0 双版本 GNU XA 宿主恢复](docs/phase-4/evidence/tc-version-matrix/README.md)：四笔原生 Prepared 分支在真实控制行等待时 SIGKILL，第二正常宿主完成，第三宿主重开 Completed。145 条原帧、四份类型化未知 End、两份迟到原失败响应及八次正式重开通过独立核验；112 项完整反例及归档复验、双版本四条目标严格检查通过，897 个生产文件不变。安全/故障组合、完整版本矩阵及全计划继续开放。

[原始 TC 2.5.0 双版本 GNU TCC 宿主恢复](docs/phase-4/evidence/tc-version-matrix/README.md)：delayed/immediate × commit/rollback 八组、十六个原分支，八次实际 SIGKILL 后由第二宿主完成；240 条原帧、十二次上报、二十条持久上下文版本及十六次正式日志重开通过独立核验。八次 End 保留实际超时未知结果，终态由原回调、Fence、业务和日志共同证明。207 项完整反例及归档复验、三项观测回归与双版本目标严格检查通过，897 个生产文件不变。GNU XA、安全组合及全计划保持开放。

[原始 TC 2.5.0 双版本 GNU AT 宿主恢复](docs/phase-4/evidence/tc-version-matrix/README.md)：四次真实 SIGKILL、八次正式日志重开，改写 Undo 后出现十九份可重试拒绝；恢复原字节后同一第二宿主完成四个原分支。161 条原帧、四份原 Java Undo、70 项完整反例及归档复验、四条目标严格检查通过；897 个生产文件不变。GNU TCC/XA 恢复、安全组合和全计划继续开放。

[原始 TC 2.5.0 双版本 GNU 正常矩阵](docs/phase-4/evidence/tc-version-matrix/README.md)：真实 ELF 的 AT/原生 rbatis、TCC、XA 提交/回滚十二组、二十个唯一原分支，942 条原帧及十二份原 Java Undo 精确语义核验通过。保留失败现场，以合格七组加剩余五组汇总，未重跑那七组业务；六条 GNU/Windows 目标严格检查通过，897 个生产文件不变。GNU 恢复、安全组合、完整版本矩阵及全部计划继续开放。

[原始 TC 2.5.0 双版本 XA 宿主恢复](docs/phase-4/evidence/tc-version-matrix/README.md)：四笔原事务、四次强杀后由第二正常宿主接管，第三宿主重开 Completed；139 条原帧、20 条内核归属连接、原生 XA 方向/命令和物理终态通过独立核验。四次 End 保留实际未知结果，三份迟到 FailedStore/Finished 原失败另行保留。100 项完整证据反例生成及归档复验、双版本四条目标严格检查、三个身份测试通过，897 个生产文件不变。GNU、安全组合、完整版本矩阵和全计划继续开放。

[原始 TC 2.5.0 双版本 TCC 宿主恢复](docs/phase-4/evidence/tc-version-matrix/README.md)：delayed/immediate × commit/rollback 共八笔事务、十六个分支，八次强杀后由原 TC 重试完成；十二次报告、二十条上下文版本、232 条原帧及十六次正式日志重开通过独立核验。八次原 End 均为超时型 UnknownOutcome，终态由后续原回调与实际 Fence/业务状态证明。167 项完整证据反例生成及归档复验、双版本目标严格检查通过，897 个生产文件不变。XA 恢复、GNU、安全组合和全计划继续开放。

[原始 TC 2.5.0 双版本 AT 宿主强杀恢复](docs/phase-4/evidence/tc-version-matrix/README.md)：四笔原生 rbatis 事务在持久 Pending 后实际强杀；改写 Undo 后出现十份原可重试拒绝，恢复原字节后由同一第二宿主完成四个原分支。20 条内核归属连接、118 条原帧、正式日志重开与四份原始 Java Undo 核验通过；34 项完整证据反例复验、七项检查器测试及双版本目标严格检查通过。897 个生产文件不变。TCC/XA 恢复、GNU、安全组合和全部计划继续开放。

[原始 TC 2.5.0 双版本 Windows 正常矩阵](docs/phase-4/evidence/tc-version-matrix/README.md)：AT/原生 rbatis、TCC、XA 的 commit/rollback 共 12 组、20 笔事务与 20 分支通过原帧及物理终态核验；12 份 Undo 经原始 Java 2.5.0 parser 及精确小数复核。29 项完整反例生成和复验、9 项 Python 测试、双版本实际目标严格检查通过；897 个生产文件不变。原发布物/旧版入口保持，三个额外客户端 JAR 仅用于独立 oracle。恢复、GNU、安全组合、完整版本矩阵及全部计划继续开放。

[TCC 正常宿主双版本一小时联试](docs/phase-4/evidence/mysql-rm-host-tcc-sustained/README.md)：原 TC 共 11,988 笔全局事务、23,976 分支和 17,982 次上下文报告通过逐笔核验；60 项完整运行反例、56 项短运行反例及 2 项汇总拒绝对照通过。修复实际并发 Try 的 RR 间隙锁死锁，16 项真实 MySQL Fence 回归及双版本受影响检查通过。原运行未因汇总恢复而重跑；容量、保留、完整生产及全部计划仍开放。

[TCC 数据库证书与凭据联合切换](docs/phase-4/evidence/mysql-rm-host-tcc-certificates/README.md)：双 GNU、delayed/immediate 共 16 笔原 TC 事务、32 分支、8 次强杀切换接管通过；64 次证书认证、16 次原 JDBC 新连接及 8 次有效新口令/旧信任启动拒绝独立核验，原 Pending 保持并由 B-only 信任宿主完成原分支。原双口令 96 次认证及 66 项重算摘要反例通过；63 条批准 TC 通道、20 个 TC/20 个数据库 TLS 拒绝场景复核通过。897 个生产 Rust/Cargo 文件不变，220 个容器清理复查为空。首轮 URL 缺少多行匹配的中断现场保留；owner 验收修订复用已完成矩阵及 28 项凭据反例，未重跑事务。Windows 宿主/完整工作区/AT/XA 未重跑；证书到期/吊销、客户端根迁移、保留、负载及完整计划仍开放。

[TCC 数据库双口令轮换与原分支接管](docs/phase-4/evidence/mysql-rm-host-tcc-credentials/README.md)：双 GNU、delayed/immediate 共 16 笔原 TC 事务、32 分支、8 次强杀接管通过；96 次新建 TLS 认证含 32 次旧/新口令拒绝，8 次退役旧口令启动保持原 Pending 和物理状态，新口令完成原分支。X509/插件/窄授权四阶段核对，28 项重算摘要反例和三项脱敏测试通过。59 条 TC 批准连接、20 个 TC/20 个数据库 TLS 拒绝场景复核通过；897 个生产 Rust/Cargo 文件不变，168 个容器清理复查为空。快速拒绝进程的验收观察修订未重跑事务；Windows 宿主/功能测试、完整工作区和 AT/XA 本轮未重跑，合格组 6 项 Windows 证书导出测试实际通过。证书生命周期、保留、负载、完整生产及全部计划继续开放。

[TCC TC mTLS 与报告故障联合验收](docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls-faults/README.md)：双 Rust GNU、delayed/immediate × 丢失/取消/明确拒绝六组共 24 笔事务、48 分支、24 次报告、12 次强杀接管通过；16 份原成功响应丢弃、8 次取消与 8 份原 FailedStore(18) 独立核验。91 条批准连接、60 个 TC 拒绝场景、60 次数据库 TLS 拒绝及 156 项重算摘要反例复核通过。36 项 GNU 帧组件与 Windows 各三项帧测试、双平台相关严格检查通过，897 个生产 Rust/Cargo 文件不变；391 个容器清理复查为空。末组证据复制空间不足后仅补反例，原事务未重跑。完整工作区/AT/XA 本轮未重跑；证书生命周期、保留、长期负载、完整生产及全部计划继续开放。

[TCC 正常宿主 TC mTLS 前端验收](docs/phase-4/evidence/mysql-rm-host-tcc-tc-mtls/README.md)：双 Rust GNU、delayed/immediate 的 16 笔原 TC 事务、32 分支、24 次报告和 8 次强杀接管通过测试侧车前端 TLS1.3；62 条接受连接逐一核对原生帧/证书，6 次批准 TM 重注册未重放 Begin/End，8 个接管宿主使用预批准 B。20 个 TC 拒绝场景、20 次数据库 TLS 拒绝及 40 项证据反例统一复核通过；正常进程仅挂载各自客户端材料。Windows 目标包各 22 passed / 7 ignored，相关双平台严格检查与 3 个就绪竞争回归通过。生产 Rust/Cargo 897 文件不变；另做一笔 Rust 1.99 默认 TC 明文路径提交回归。187 个容器清理复查为空，烟测/读取竞争/验收修订现场保留，已完成 delayed 八笔现场未因验收修订重跑。完整工作区和 AT/XA 本轮未重跑；TC mTLS 联合报告故障、证书生命周期/保留/负载及完整计划继续开放。

[TCC 报告故障与分离授权/TLS 联合验收](docs/phase-4/evidence/mysql-rm-host-tcc-security-faults/README.md)：双 Rust GNU、delayed/immediate × 丢失/取消/原 TC 明确拒绝六组共 24 笔回滚、48 分支、24 次报告与 12 次强杀接管通过。实际 TLS TC 账号撤权产生原 FailedStore(18)，未确认 Try 不提交；972 项权限探测含 648 项拒绝、24 次跨角色口令拒绝、60 次 TLS 启动拒绝及 90 项重算摘要证据反例统一复核通过。60 项实际 GNU 组件、96 次健康转换和 372 个只读探测会话通过；生产 Rust/Cargo 897 文件不变。198 个合格运行及 2 个初始化失败容器按完整 owner 标签复查为空；失败现场保留，合格组未重跑。Windows/Clippy、完整工作区和 AT/XA 本轮未重跑；TC 网络 mTLS、轮换/保留、长期负载、安全总门禁与全计划继续开放。

[TCC 分离授权与 MySQL TLS](docs/phase-4/evidence/mysql-rm-host-tcc-security/README.md)：双 Rust GNU、delayed/immediate 共 16 笔事务、32 分支、24 次报告和 8 次强杀接管通过。324 项权限探测含 216 项拒绝、8 次跨角色口令拒绝、20 次 TLS 启动拒绝及 18 项语义反例通过，实际业务账号/TLS 会话来源独立核对。新增写入器/RM 授权模板与部署说明；生产 Rust/Cargo 897 文件不变。Windows 目标包各 22 passed / 6 ignored，相关双平台严格检查通过；101 个跟踪容器清理复查为零。控制器空间不足现场保留，仅失败前置的 immediate 组独立恢复。联合报告故障、安全总门禁、负载及全计划继续开放；完整工作区和 AT/XA 本轮未重跑。

[原 TC 报告存储失败的明确拒绝](docs/phase-4/evidence/mysql-rm-host-tcc-report-reject/README.md)：双 Rust GNU、delayed/immediate 共八笔回滚、十六分支、八份真实 FailedStore(18) 响应与四次强杀接管通过。独立 TC 账号临时撤销 branch_table UPDATE，MySQL 1142 与恢复权限均实测；代理只等待原请求，不伪造拒绝。Rust 保留原回执并返回 DefiniteRejected，未确认 Try 不提交；本地尝试版本为 9、TC 原参数为 7，正常宿主按已知原版本完成空回滚。十二项语义反例拒绝，Windows 目标包各 22 passed / 5 ignored，相关严格检查通过。生产 Rust/Cargo 897 文件不变，66 个容器清理复查为零。TCC 应用权限/TLS/负载、完整数据库故障及后续计划继续开放；完整工作区和 AT/XA 本轮未重跑。

[TCC 立即/延迟报告丢失与取消完整矩阵](docs/phase-4/evidence/mysql-rm-host-tcc-report-faults/README.md)：双 Rust GNU、原 Java TC/MySQL 的四组共 16 笔回滚、32 分支、16 份原成功响应丢弃、8 次等待取消和 8 次强杀接管通过。取消前保留正式回执，独立确认原响应持有及业务连接退休；未确认 Try 不提交，immediate 不执行第二次报告/final。24 项重算摘要语义反例拒绝，Windows 目标包各 22 passed / 5 ignored，双平台相关严格检查通过。生产 Rust/Cargo 897 文件不变，102 个容器清理复查为零。末组证据复制空间不足后未重跑事务，独立补核通过且中断现场保留。明确拒绝、权限/TLS/负载及完整后续计划继续开放；完整工作区和 AT/XA 本轮未重跑。

[TCC 成功报告响应丢失与正常宿主恢复](docs/phase-4/evidence/mysql-rm-host-tcc-report-loss/README.md)：双 Rust GNU、原 Java TC/MySQL 的四笔回滚、八分支、四份真实成功响应丢弃与两次强杀接管通过。未知结果保留原回执，未确认 Try 回滚，原 TM 唯一 Rollback 后动态分支完成空回滚；上下文新版本、原日志和实际 SQL 独立核验。六项重算摘要语义反例拒绝，Windows 目标包各 22 passed / 5 ignored，双平台相关严格检查通过。生产 Rust/Cargo 897 文件不变，完整工作区和 AT/XA 本轮未重跑；报告取消/明确拒绝、immediate 故障、权限/TLS/负载及全计划继续开放。

[正常 TCC 宿主动态上下文更新](docs/phase-4/evidence/mysql-rm-host-tcc-dynamic/README.md)：双 Rust GNU、原 Java TC/MySQL 的 immediate/delayed 两组共 16 笔事务、32 分支、24 次报告、8 次真实锁等待强杀接管通过；原日志保留 7，TC 回调使用最新 9，精确数字及 Java 复合值字符串保持。16 项重算摘要语义反例拒绝，Windows 目标包各 22 passed / 5 ignored，双平台相关严格检查通过。897 个生产 Rust/Cargo 文件与 b07323bf 相同，完整工作区及 AT/XA 本轮未重跑；报告丢失/未知结果、最小授权/TLS/负载和完整后续计划继续开放。

[Linux TCC 宿主与 AT/XA 回归](docs/phase-4/evidence/mysql-rm-host-tcc-linux/README.md)：双 GNU、原 Linux Java TC/MySQL 的 TCC 八笔事务、十六分支、四次真实业务锁等待强杀及三十二次 readiness 切换通过，原上下文版本 0/SHA 和提交边界独立核对。十项 GNU 组件、六十二个只读探测会话及二十三项重算摘要语义反例通过；固定 ELF 后 AT 四笔 Undo 改写/恢复和 XA 八笔原分支回归另通过。897 个生产 Rust/Cargo 文件与 723edfdca 相同，本轮仅修正 Unix 测试 lint、运行器观察与产物隔离；双平台相关严格检查及 Windows 各三项目标测试通过，完整工作区未重跑。160 个跟踪容器含诊断轮次清理复查为零，失败现场保留。动态上下文更新、TCC 最小授权/TLS/负载、原 TC 数据库故障总门禁及完整 WP05/WP07/Phase4、Phase5–7 继续开放。

[正常 TCC 宿主显式业务绑定](docs/phase-4/evidence/mysql-rm-host-tcc-runtime/README.md)：新增有界真实动作集合、专用配置加载与启动入口，复用正式 Fence/上下文协议、日志和关闭控制；默认 CLI 明确拒绝无业务对象的 TCC 配置。Windows 双 Rust 原 TC 八笔全局事务、十六分支、四次 Pending 强杀接管及三十二次 schema readiness 切换通过；十一项重算摘要的语义篡改拒绝。[部署检查](docs/phase-4/evidence/mysql-rm-host-tcc-binding/README.md)另核对六类结构损坏、真实取消/超时退休、六十二个只读探测会话及十四项证据反例。双版全功能工作区各 977 passed / 458 ignored，相关严格 Clippy 与默认宿主各 19 passed / 3 ignored 通过。早期夹具失败保留；Linux TCC、AT/XA 实际事务回归、最小授权/TLS/负载和完整 WP05/WP07/Phase4、Phase5–7 保持开放。

[MySQL 数值及 NULLIF 表达式](docs/phase-2/evidence/mysql-numeric-functions/README.md)新增有界 CEIL/CEILING/FLOOR/SIGN/ROUND/TRUNCATE/NULLIF 的 SET/WHERE 支持。双 Rust 原 TC 64 笔提交/补偿、原 Java Druid/JDBC/Undo 对照通过；各 941 passed / 281 ignored、双平台四包严格检查及 GNU 28 项通过，八个源码反例和八项证据反例拒绝。默认有变化 COMMIT、完整 SQL/写入器及全计划门禁继续开放。

[单层派生 COUNT 逗号分页](docs/phase-2/evidence/rbatis-derived-pagination/README.md)已补齐：保留派生结果集的内层窗口，正确重排原 offset/count 占位符，字符串中的括号/关键词不参与词法匹配。双 Rust 原 TC 十二笔事务中的四十八次模板调用、Windows/隔离基线/GNU 各十次数据库测试通过，十八项编译源码反例和八项证据反例拒绝。完整默认工作区各 937 passed / 281 ignored、双平台严格检查与搬迁 SDK 四配置通过；SDK 数据库事务数为零。新 TC 夹具工作目录使用 E 盘，原 D 盘现场保留。未改普通 COUNT 边界、依赖、默认 COMMIT 或 Undo/SHA 格式；完整模板/插件、GNU 原 TC、WP05–07 及后续全计划继续。

[rbatis HTML 与手写分页模板](docs/phase-2/evidence/rbatis-html-pagination/README.md)：原 HTML Page 自动分页、HTML/Python 手写 COUNT(1)/LIMIT offset,count 已通过密封 AST 等价计划接入；保留普通 SELECT/COUNT 的旧边界，参数换序、统计前预算与字面量谓词通过验证。两版真实原 TC 十二笔事务中执行三十六次未提交事务模板读取，原 Undo/SHA/锁/回调通过；Windows 原工作区、隔离副本与 GNU 数据库测试各八次通过，十六项编译源码反例和八项证据反例拒绝。完整默认工作区各 935 passed / 280 ignored、双平台严格检查及搬迁 SDK 四配置通过；SDK 不计数据库事务。未新增依赖或放开默认 COMMIT，完整模板/插件、GNU 原 TC 联试、WP05–07 与后续全计划继续开放。

[rbatis 分页并发与 GNU 验收](docs/phase-2/evidence/rbatis-native-pagination/SEQUENCE.md)：两版 Windows 在独立 MySQL 观察者确认真实元数据锁等待后重叠调用，第二次立即拒绝，解锁后首次完成也不能恢复已拒绝序列，原事务仍可读/回滚。原工作区、隔离副本和 GNU 的数据库测试各六项通过，八个编译故障程序及八项重算摘要证据反例拒绝；受影响 crate 各 8 passed / 5 ignored，双平台严格检查通过。生产 Rust/依赖未改，前次十二笔原 TC 证据重核，本次没有新增 TC 事务。完整 HTML/自定义模板/插件、GNU 原 TC 全链路及完整 WP05–07/后续计划继续开放。

[rbatis 原生分页首期链路](docs/phase-2/evidence/rbatis-native-pagination/README.md)：两版真实 MySQL 已复现旧宏缺少 PageIntercept；新增一次性拥有原执行器的分页视图，原 SQL/绑定和插件重写后均经正式准入。两版组件验证第二页/总数、RR、无统计、零匹配、非法预算、插件/写入/复用拒绝、未轮询及真实取消；原 Java TC 提交/补偿共 12 笔、原 Undo/SHA/锁/回调与四项证据反例通过。默认工作区各 928 passed / 277 ignored、两版严格检查和搬迁 SDK 四配置通过；SDK 仅检验新类型/上下文，不计数据库事务。并发分页专项、编译源码反例、GNU 与完整 HTML/模板/插件继续，默认 COMMIT 和全计划门禁保持开放。

[Axum 框架与可选 SDK 接入](docs/phase-2/evidence/java-rust-http-axum/README.md)：真实中间件限定入站 Participant 作用域，完整 HeaderMap 校验和出站身份替换/清理；默认 SDK 不引入框架。双 Rust 原 Java TC 16 笔全局事务、28 分支及四次成功 HTTP 响应丢失补偿通过；Windows 组件每版 10 项、默认工作区每版 928 passed / 276 ignored，Linux 组件共 20 项，八项编译源码反例与八项重算摘要反例通过。搬迁 SDK 四种配置实际构建运行通过，未运行数据库事务。新增依赖无告警命中，但最新完整锁扫描仍有两个既有 RustSec 项，原始失败和适用范围保留；默认有变化 COMMIT、生产安全门禁、完整 WP05–07 及后续阶段继续开放。

[正常宿主显式日志轮转](docs/phase-2/mysql-rm-host-log-rotation-guide.md)：新私有目录、单段预算及保留数量显式配置，复用原 worker 和同步/关闭监督。双 Rust 的 Linux 原 TC/rbatis/TLS 恢复四笔、16 项实际文件测试通过；后继宿主共产生 52 段，分别保留末三段，247 条原记录与累计同步报告一致。Windows 每版可观测性 60 passed、宿主 11 passed，双平台严格检查及八项证据反例通过。[证据与剩余边界](docs/phase-2/evidence/linux-host-log-rotation/README.md)。

[自有 MySQL 会话关闭修复与持续负载](docs/phase-2/evidence/mysql-metadata-peer-close/README.md)：双 Rust 1.99/1.85 同进程各 256 轮、8 并发，共 4096 笔原 Java TC 事务通过；默认 208 笔、16 项关闭场景及四项 COMMIT ACK 丢失恢复通过。仅显式启用的空闲自有连接采用对端流 EOF 关闭，保留默认/活动/未知路径及原 Java Undo、SHA 原子事务。rbatis 已集成在 `seata-orm-rbatis`；完整生产及后续阶段仍开放。

[持续负载调查](docs/phase-2/evidence/at-concurrent-load/SUSTAINED_INVESTIGATION.md)：双版本默认短矩阵 208 笔通过，256 轮持续尝试未通过，保留实际元数据连接 10048 与另一版本 Rollback 未知。已补齐有界运行、OS 采样及夹具预算，继续定位生产端口压力；不把短矩阵或测试工具交付视为持续门禁完成。

[正常宿主一次性启动控制](docs/phase-2/evidence/linux-host-startup-control/README.md)：保留原 start 接口，增加阶段关闭检查和同 Future 的 cancel_and_wait；主进程停止/日志失败等待实际初始化清理。双 Rust 真实 MySQL 八场景及运行中外部连接核对通过，另原 TC 普通/TLS/日志监督回归八笔通过。Windows 各 10 passed / 2 ignored、双平台严格检查及八项证据反例通过。修正验收器重新授权后过早断言 ready 的时序；生产源码严格核对当前输入，控制器保留实际执行快照。启动中日志 I/O 专项、阻塞 I/O、轮转采集、长期负载及完整 WP05–07/Phase 5–7 保持开放。

[正常宿主日志任务故障监督](docs/phase-2/evidence/linux-host-log-supervision/README.md)：旧版两进程容量失败后仍 ready 的红色对照已复现；新实现双 Rust 1.99/1.85 四个正常容量宿主无外部信号退出 1，监听/数据库关闭，原 Pending/Undo/业务/控制终态保持，后继宿主完成原四笔提交/回滚。Windows 各 10 passed / 1 ignored、五个子进程场景、双平台严格检查及八项重算摘要反例通过。启动中故障专项、阻塞 I/O、轮转采集、长期负载和完整 WP05–07/Phase 5–7 继续开放。

[正常 RM 进程有界文件日志](docs/phase-2/evidence/linux-rm-host-logging/README.md)：显式配置才创建新文件并安装订阅器，拒绝覆盖，业务关闭后排空/同步，日志失败保留独立诊断。双 Rust Linux 四笔原 TC 事务共 240 条正式日志与 0600/最终同步报告相符；关闭日志的两笔回归通过。Windows 宿主各 10 passed / 1 ignored、四个子进程场景、双平台严格检查及七项证据反例通过。实际宿主容量耗尽/监督、轮转留存、远程采集、长期负载与完整 WP05–07/Phase 5–7 继续开放。

[Linux 隔离与数据库最小授权组合](docs/phase-2/evidence/linux-rm-host-privileges/README.md)：双 Rust 1.99/1.85 四笔原 TC 提交/回滚、100 次实际数据库权限拒绝、受限 rbatis CRUD/隐藏约束拒绝通过。八个正常宿主保持既有 OS 隔离；恢复原 Undo 字节后撤权故障实际 1142，业务/Undo/终态不推进，同内核 PID readiness 503、重新授权后 200 并完成原分支。原始 HTTP/数据库/帧及九项重算摘要反例核验通过。生产 Rust 与锁未改；完整写入器准入、独立主机/systemd、长期负载及完整 WP05–07/Phase 5–7 仍开放。

[Linux 正常宿主运行权限隔离](docs/phase-2/evidence/linux-rm-host-isolation/README.md)：双 Rust 1.99/1.85 四笔原 TC 提交/回滚通过，八个宿主实际 UID/GID 65532、零 capabilities、no-new-privileges、只读根及配置/证书挂载通过。32 次真实写入拒绝、8 次日志创建/同步/删除及原 Pending 强杀恢复通过；既有 root 日志未交接的实际失败已保留，部署控制器交接后原分支收敛。双版 GNU 严格检查和六项重算摘要反例通过。数据库最小授权完整组合、独立主机/systemd、长期负载及完整 WP05–07/Phase 5–7 继续开放。

[宿主首次等待前信号修复与双 Rust Linux 联试](docs/phase-2/evidence/host-early-signals/README.md)：真实旧版 SIGINT 丢失已复现；Unix 构造时注册后，Rust 1.99/1.85 的四个 Linux 信号用例通过，取消等待后可继续接收。两版另完成 mTLS/数据库 TLS 原 TC 提交与回滚共四笔，改写 Undo 拒绝、恢复原字节同分支成功。Windows 宿主各 8 项及双平台严格检查通过，六项重算摘要反例拒绝。以下既有记录保留历史范围；其中“Rust 1.85 Linux 未验证”已由本次选定组合更新，完整生产、长期负载及 WP07/Phase 5–7 仍开放。

[Linux TC mTLS 与续期恢复](docs/phase-2/evidence/linux-tc-mtls/README.md)：Linux 测试侧车终止 TLS 1.3，校验客户端证书与叶指纹；正常宿主强杀后使用续期身份继续原 Pending，原 TC 提交/回滚两笔通过。五种 TC 身份拒绝、MySQL TLS/X509、原始帧与字节计数通过，另四笔普通/数据库 TLS 回归通过。侧车为验收夹具，Rust 1.85 Linux 与完整生产验收继续开放。

[Linux MySQL TLS 与宿主恢复](docs/phase-2/evidence/linux-rm-host-database-tls/README.md)：Rust 1.99 的 TLS 1.3/X509 提交与回滚两笔通过，五种真实错误配置均在数据库连接阶段拒绝。两代宿主的实际 cipher、强杀后同分支 Undo 恢复、SIGTERM 及连接释放核验通过，同版普通路径两笔回归通过。生产实现未改；Rust 1.85 Linux、TC mTLS 与完整生产验收仍开放。

[Linux 正常宿主强杀恢复](docs/phase-2/evidence/linux-rm-host-recovery/README.md)：Rust 1.99 的正常功能 RM 宿主、rbatis 生产者、原 Java TC 与 MySQL 实际 Linux 提交/回滚两笔通过。两次 SIGKILL 后原 Pending 重开，改写 Undo 被原 TC 回调拒绝，原字节恢复后同分支完成；两次 SIGTERM 清理及原 Java Undo parser 通过。生产实现与实验门槛未改；Rust 1.85 Linux 和完整生产门禁仍开放。

[Linux/MySQL 摘要恢复](docs/phase-2/evidence/linux-mysql-recovery/README.md)：Rust 1.99 实际 Linux/MySQL 96 passed / 7 ignored；独立恢复进程拒绝合法等长 Undo 改写，恢复原字节后另一进程观察 Applied，原 RM 同分支回调完成并保留原 Guard。双 Windows 目标回归及严格检查通过，生产实现未改；Rust 1.85 Linux 与完整生产验收仍开放。

[Linux 组件与真实信号验收](docs/phase-2/evidence/linux-runtime/README.md)：Rust 1.99 GNU ELF 在既有 Ubuntu 容器中实际运行，29 个协议/传输/TM 测试程序 232 passed / 12 ignored，另有 SIGINT、SIGTERM 重复信号与原事务排空两项通过。没有修改生产实现；Rust 1.85 Linux 和完整生产门禁继续开放。

[分离部署授权与回调撤权恢复](docs/phase-2/evidence/mysql-rm-host-privileges/README.md)已交付写入器、独立 RM 宿主及锁定元数据定义者的显式 SQL 模板。运行账号无需 ALL/PROCESS/TRIGGER/REFERENCES 或永久 DDL，绑定只读、Undo 不可改写、宿主摘要/见证和提交尝试表受限。固定原 TC/MySQL、实际 X509/TLS 1.3 的双 Rust 四笔事务、50 项真实权限拒绝及隐藏约束/原生 CRUD 通过；撤销次宿主 Undo DELETE 后实际 1142 且业务/Undo/终态不推进，恢复权限后同 PID 同分支完成。原 Java Undo、SHA、锁、逐连接内核 PID 与原回调核验通过；各 912 passed / 428 ignored、严格检查及十二项重算摘要后的证据反例通过。业务 DML 凭据仍属于信任域，全部写入器封闭、权限健康探针、证书生命周期/Linux/长负载、完整 WP05/WP07 与 Phase 5–7 保持开放。

[原生 ORM 批量与分块回执验收](docs/phase-2/evidence/rbatis-batches/README.md)已完成 rbatis `insert_batch` 和 SeaORM `insert_many.exec`/`exec_without_returning` 的双 Rust 1.99/1.85 原 TC 提交及补偿，共 56 笔。全部生成、混合显式键、首行缺省列、六行分三块、完整精确值、同分支三个 Undo/SHA/精确锁及原 Java parser 通过；真实第二块 1062 后原事务毒化并回滚、历史数量不变。分块原回执 101/115/129 与最后一行 136 分别核验，rbatis 聚合返回 129；原生零 Decimal 显示 `0` 单独记录，数据库和 Java Undo 的 scale 4 继续严格检查。各 912 passed / 428 ignored，四包严格 Clippy、默认功能及四次隔离原 ID 映射反例通过。完整 ORM/SQL/写入器、WP05/WP07 与 Phase 5–7 仍开放。

![Rust](https://img.shields.io/badge/language-Rust-orange?logo=rust)
![License](https://img.shields.io/badge/license-Apache--2.0-blue)
![Roadmap](https://img.shields.io/badge/roadmap-V1%20Client%20%E2%86%92%20Rust%20TC-success)

**Rust-native distributed transaction infrastructure in the Apache Seata ecosystem.**

Seata-Rust follows a staged strategy:

1. **V1 — Java TC compatibility:** implement Rust TM/RM and protocol compatibility, reusing the mature Java Seata Transaction Coordinator.
2. **V2 — Native Rust TC:** progressively implement transaction coordination, persistence, recovery, locking and cluster capabilities in Rust.
3. **Long term — Seata ecosystem coverage:** expand transaction modes, database/ORM adapters, discovery, observability and multi-language interoperability.

正常 MySQL RM 宿主支持[显式业务表权限健康](docs/phase-2/mysql-rm-host-access-health-guide.md)：真实 MySQL 仅准备固定 DML，撤权或当前约束不满足时就绪返回 503，恢复后同进程回到 200。[双版本现场](docs/phase-2/evidence/mysql-rm-host-access-health/README.md)包含原 TC 四笔恢复、28 项 HTTP 故障和两个真实代码反例；完整生产门禁继续开放。

## Architecture & Roadmap

正式 MySQL SDK 已增加[维护驱动构建门禁](docs/phase-2/mysql-driver-profile-guide.md)：外部应用漏配根 SQLx patch 或维护配置版本不匹配时拒绝构建，保持默认和扩展配置一致。双版本十二项外部编译矩阵及各 927 passed / 433 ignored 回归通过；认证字节和事务实现未改，见[证据](docs/phase-2/evidence/mysql-driver-profile/README.md)。

[HTTP 与真实 Java/Rust 数据库事务串联](docs/phase-2/evidence/java-rust-http-global/README.md)已通过双版本 16 笔原全局事务、28 个分支。Java 身份仅来自实际 HTTP TX_XID；四次完整原 200 响应丢失后，Rust 不重发业务并由原 TC 补偿双方。生产 API 未变，完整生产 RPC/部署门禁继续开放。

正式 TM 提供[HTTP XID 传播](docs/phase-2/http-xid-propagation-guide.md)：使用原 Java `TX_XID`，拒绝重复身份，清理无事务请求的旧头，并通过异步作用域隔离 Participant。双 Rust 工具链的原 Java 拦截器双向回环 HTTP 及真实代码反例见[证据](docs/phase-2/evidence/http-xid-propagation/README.md)；框架自动配置与业务数据库全链路仍待集成验收。

[Java/Rust 同全局事务联试](docs/phase-2/evidence/java-rust-same-global/README.md)已完成双版本 12 笔原 XID、20 个真实分支：同资源同一行和不同 schema 均通过提交、整体补偿及 Java 本地失败回滚。使用原 Java RM 与正式 Rust TM/RM/rbatis；生产 RPC、公开提交及完整 V1 门禁继续验收。

MySQL AT 已补齐[单表 UPDATE/DELETE 排序限行](docs/phase-2/evidence/mysql-dml-selection/README.md)：前镜像保留原 ORDER/LIMIT，后镜像按选中原主键对齐。双版本 64 笔原 TC 提交/补偿、原 Java 参数化选行与 Undo 对照通过；完整 SQL、生产门禁和后续阶段继续开放。

正式 Rust workspace 现包含 Protocol、Transport、TM、RM、AT、MySQL、XA、TCC 和可观测性等十五个 crate。WP01–WP04 已通过批准的初期组件与固定 Java TC 验收；完整 V1 和生产发布门禁仍开放。

MySQL AT 已实现真实 SQL 执行、元数据与前后镜像、Java Undo 格式、原子持久化、SHA-256 校验、正式回调及跨进程恢复。[显式 UTC 的 DATETIME 精确读写及主键](docs/phase-2/evidence/mysql-datetime/README.md)已取得原 Java/双 Rust 验证；[TIMESTAMP 原生时间点及正式回调](docs/phase-2/evidence/mysql-timestamp/README.md)也已通过选定 UTC 现场，[强杀后独立进程恢复](docs/phase-2/evidence/mysql-timestamp-restart/README.md)已补验；非主键 JSON 列已通过[原 Java 格式与正式补偿对照](docs/phase-2/evidence/mysql-json/README.md)。有变化 COMMIT 仍需明确启用 `experimental_changed_commit`，完整 WP05 与生产准入尚未完成。详见[能力与恢复指南](docs/phase-2/v1-feature-matrix-and-recovery-guide.md)。

[正式 rbatis 原事务适配](docs/phase-2/evidence/rbatis-mysql/README.md)已接入原生 Executor/CRUD/精确读取与原回执，消费执行器后继续同一 AT 事务。双版本十二笔原 TC 提交/补偿、原 Java Undo/SHA/锁/回调、快照/预算/取消和丢弃通过；当次工作区各 861 passed / 420 ignored。完整插件/类型生态、SQL/全部写入器及生产门禁继续开放。

可选 `xa` / `tcc` 已提供正式 MySQL 资源：XA 登记、PREPARE/二阶段及恢复；TCC Fence、空回滚、悬挂防护与动态上下文报告。固定原 Java TC、Rust 1.99 / 1.85 和真实 MySQL 已有选定故障矩阵证据，完整模式验收仍开放，见 [XA 契约](docs/phase-2/mysql-xa-contract.md)和 [TCC 契约](docs/phase-2/tcc-contract.md)。

[写入 LIKE 与完整当前 SQL 矩阵](docs/phase-2/evidence/write-like-full-matrix/README.md)已通过双版本 192 笔原 Java TC 提交/补偿；48 项接受、36 项拒绝及零匹配检查通过。新增 LIKE 的同支持模式的原 Java Druid/JDBC 对照、原 Undo/SHA/锁/回调和各 873 passed / 421 ignored、五包严格 Clippy 通过。完整 SQL/全部写入器及生产门禁继续开放。

[配置与登记就绪入口](docs/phase-2/evidence/client-configuration/README.md)已新增严格 JSON 配置、显式运行时资产注入及等待全部启用角色 ready 的启动路径。双版本十二笔原 TC 事务、实际 TCP/mTLS、资源修订、失败清理/Pending 保留、默认/仅 JSON 功能及未知字段隔离反例通过；当次工作区各 887 passed / 422 ignored。部署运维和完整生产门禁继续开放。

[统一客户端入口](crates/seata_client/README.md)现已统一 TM/RM 的角色、身份、显式传输策略和生命周期。双 Rust 原 Java TC 十二笔事务、实际 TCP/mTLS、启动失败清理、取消及 Pending 日志保留验证通过；当次全工作区各 870 passed / 421 ignored。[验收证据](docs/phase-2/evidence/client-mysql/README.md)。WP05/WP07 和完整生产门禁继续开放。

当前范围与原 Phase 0–7 差距见[全计划状态核对](docs/architecture/delivery-requirement-audit_20261128.md)。Rust TC、集群和完整生态尚未交付。

正式 `seata-orm-seaorm` 已接入 SeaORM 1.1 实体 DML 构建器，在原 MySQL AT 事务中保持有序精确绑定。双 Rust 的十二笔真实提交/补偿、原 Java Undo parser 读取及完整字段核验通过；可选借用式原生 ConnectionTrait、基本模型返回与有界快照读取现已通过双版本原 TC 验证，完整 ORM 其余范围继续交付。[原生连接验收](docs/phase-2/evidence/seaorm-borrowed/README.md)。[接入说明](crates/seata_orm_seaorm/README.md)、[验收证据](docs/phase-2/evidence/seaorm-mysql/README.md)。 现新增原语句计数/ID 回执 API，双版本大整数与十二笔事务通过；正式单行自增键镜像定位及零键补偿现已通过双版本 52 笔原 TC 事务，完整 ORM 继续实施。[自增验收](docs/phase-2/evidence/mysql-auto-increment/README.md)。[回执验收](docs/phase-2/evidence/mysql-statement-result/README.md)。

当前根构建通过明确的本地 SQLx 认证补丁移除旧 `rsa`，保留 Rust 1.85；十八笔真实认证/AT 事务与八项拒绝通过。[显式 SDK 导出与消费者模板](docs/phase-2/sdk-consumer-guide.md)现提供完整源码/许可证、可复现 ZIP 和独立应用根六项 patch；双版本默认/扩展消费者构建、运行及四次实际 MySQL 冷认证通过。子 crate 不会自动继承 patch，crates.io/上游集成、time/SQLite 锁项审查及完整生产门禁仍开放。[认证处置范围](docs/phase-2/evidence/mysql-rsa-auth/README.md)、[消费者证据](docs/phase-2/evidence/sdk-consumer/README.md)。

- [全计划交付进度](docs/delivery-progress.md) — Phase 0–7 完整范围、当前证据和未完成门槛。
- [V1 能力矩阵与恢复指南](docs/phase-2/v1-feature-matrix-and-recovery-guide.md) — 当前可核验配置、实验性 MySQL 恢复边界及操作约束。

- [Seata-Rust Architecture & Roadmap](docs/architecture/SEATA_RUST_ARCHITECTURE_PLAN.md) — overall vision, module matrix, execution flows, staged roadmap and V1 acceptance goals.
- [Phase 0 Research Index](docs/phase-0/README.md) — pinned upstream snapshots and all Phase 0 deliverables.
- [Java TC State Transition Matrix](docs/phase-0/java-tc-state-transition-matrix.md) — global/branch states, retry, timeout and recovery.
- [Java TC Retry-Timeout Recovery Audit](docs/phase-0/java-tc-retry-timeout-recovery.md) — storage-mode asymmetry and operator retry semantics.
- [V1 Payload Golden Vectors](docs/phase-0/protocol-golden-vectors.md) — codec-body and serialized-payload vectors with explicit certification status.
- [Java V1 Frame Compatibility](docs/phase-0/protocol-v1-frame-compatibility.md) — Java V1 frame source audit and runtime test gates.
- [Go Golden Vector Runner](tools/go-golden-vectors/verify.sh) — reproducible pinned Go codec and frame verification harness.
- [Java V1 Frame Runner](tools/java-v1-golden/verify.sh) — reproducible pinned Java decoder/encoder frame round-trip test.
- [TM/TC/RM Call Chains](docs/phase-0/tm-tc-rm-call-chains.md) — method-level flows and failure matrix.
- [Java TC Request Exception Matrix](docs/phase-0/java-tc-request-exception-matrix.md) — per-request exception and response semantics.
- [Seata-Go Transport Semantics](docs/phase-0/seata-go-transport-timeout-semantics.md) — timeout, correlation, late responses and RM reconnect.
- [V1 Implementation Acceptance Checklist](docs/phase-0/v1-implementation-acceptance-checklist.md) — dependency-ordered V1 work packages and test gates.
- [Phase 0 Validation Ledger](docs/phase-0/validation-ledger.md) — pinned source SHAs, runtime evidence and WP-00 gates.
- [Protocol Compatibility CI](.github/workflows/phase-0-protocol-compatibility.yml) — automated pinned Go and Java V1 protocol tests.
- [Java TC Live Integration Plan](docs/phase-0/java-tc-live-integration-plan.md) — Phase 0.9 live TC test topology and acceptance gates.
- [V1 TM/RM Registration Wire Contract](docs/phase-0/registration-v1-wire-contract.md) — pinned Java/Go RegisterTM/RegisterRM wire layout and V1 server channel selection.
- [Java TC Integration Harness](tools/java-tc-integration/README.md) — pinned Java TC FILE build/start/stop/reset scripts.
- [Java TC Bootstrap CI](.github/workflows/phase-0-java-tc-file-smoke.yml) — builds and starts the pinned Java TC in CI.
- [RSeata Reference Disposition](docs/phase-0/rseata-module-disposition.md) — third-party Rust reference audit, not a migration plan.
- [Architecture Decision Records](docs/adr/README.md) — accepted and proposed architecture decisions.

### Phase 0 scope

Phase 0 is research and specification only. It establishes source provenance, protocol facts, state semantics, compatibility risks and ADRs before implementation begins. **No application/business code is being started in this phase.**

The Phase 0 documents distinguish source-verified facts, test-verified behavior, inference and unknowns. A README claim, source directory, Cargo feature or matching enum name is not considered proof of compatibility.

## Reference Projects

- [Apache Seata Java 2.x](https://github.com/apache/incubator-seata/tree/2.x)
- [Apache Seata-Go v2](https://github.com/apache/incubator-seata-go)
- [RSeata](https://github.com/oulover/rseata)

## Project Status

WP01–WP04 已在批准的初期配置范围内取得组件和固定 Java TC 验收证据；WP05–WP07、完整 WP00-R 和生产发布门禁仍开放。当前不声明完整 V1 或生产可用，详见[能力矩阵](docs/phase-2/v1-feature-matrix-and-recovery-guide.md)。

## License

Apache-2.0. Review upstream NOTICE, license headers and third-party dependency obligations before reusing upstream code or definitions.


WP05新增[受限真实业务执行、前后镜像与内存Undo准备](docs/phase-2/evidence/mysql-execution-gate/README.md)；同事务Undo持久化、正式注册/提交未知及全部后续计划继续。


WP05补齐[原生MySQL类型身份与选定原Java Undo格式对照](docs/phase-2/evidence/mysql-type-gate/README.md)；双向Rust codec及同事务Undo继续。

WP05推进[SQL parser core原对象迁移](docs/phase-2/evidence/sqlparser-index-gate/README.md)：基础值对象、ColumnMeta、IndexMeta及异常传播已验证，累计57个原案例双工具链差分匹配；完整31对象／76案例迁移仍在实施。 [TableMeta主键集合依赖](docs/phase-2/evidence/sqlparser-table-prerequisites-gate/README.md)已验证，主对象仍待完成。 [Locale上下文依赖](docs/phase-2/evidence/sqlparser-locale-gate/README.md)已差分验证，默认Locale及表映射集成继续实施。


[TableMeta首期差分](docs/phase-2/evidence/sqlparser-table-gate/README.md)：原76案例双工具链MATCH，TableMeta仍PARTIAL，源对象13完整/1部分/17缺失；完整交付继续OPEN。

可选原生 ORM 连接现支持受控单表 COUNT(*)、原生分页/分页流和只读 LIKE；双版本实际统计 3006 行并验证十二笔原 TC 实体提交/补偿，全工作区各 853 passed / 419 ignored。[分页验收与范围](docs/phase-2/evidence/seaorm-pagination/README.md)。完整 ORM 与其余计划继续实施；rbatis 后续已接入，见上方正式适配验收。


[认证 HTTP 存活/就绪探针](docs/phase-2/evidence/client-health/README.md)新增可选原生登记就绪与单向排空控制。双 Rust 全工作区各 891 passed / 422 ignored，严格 Clippy、默认回归及登记绕过反例通过验证。RM host 进程实现与原 TC 重启恢复、完整部署和生产门禁继续实施。


[MySQL RM host 运行入口](docs/phase-2/evidence/mysql-rm-host/README.md)新增真实进程配置、严格绑定准入、原 TC 登记、认证探针和独立清理。双版本十八个进程场景、各 895 passed / 422 ignored、严格 Clippy 与 Windows release 检查通过。空日志重开不等同于 Pending 恢复；同一分支的进程接管与 Undo 改写/恢复联试继续实施。


[RM host 的 Pending 接管与 Undo 摘要恢复](docs/phase-2/evidence/mysql-rm-host-recovery/README.md)已通过双 Rust、提交/回滚四笔原 TC 事务：真实 Pending 后杀死首个宿主，第二宿主拒绝改写 Undo，恢复原字节后同一分支完成，日志重开为 Completed。rbatis 业务写入和原 Undo/SHA 共用原事务，原 Java parser 与原帧核验通过；各 895 passed / 423 ignored。完整生产与其余计划继续实施。


[RM host mTLS 接入](docs/phase-2/evidence/mysql-rm-host-tls/README.md)已通过双 Rust 三十六个实际进程场景：真实双向握手/原 TC 登记、错误 SAN/根/客户端拒绝及六类材料预算/格式拒绝。明确采用认证回环 TLS 终结器，不冒充原 TC 原生 TLS。各 895 passed / 423 ignored、严格 Clippy 与 Windows 发布检查通过；证书运维及完整生产门禁继续。


[mTLS 换证接管与 Pending 恢复](docs/phase-2/evidence/mysql-rm-host-renewal/README.md)通过双 Rust、提交/回滚四笔原 TC 事务。生产者和首宿主使用旧证书，第二宿主使用同 CA 新证书/密钥，在同一 TC 信任边界恢复原 Pending；改写 Undo 拒绝、恢复原字节后同分支完成。各 895 passed / 424 ignored、严格 Clippy 通过。热加载、吊销和完整生产门禁继续。


[有界 MySQL 标量函数](docs/phase-2/evidence/mysql-scalar-functions/README.md)新增 ABS、IFNULL、COALESCE 的 SET/WHERE 支持。双版本新增 64 笔原 TC 事务与原 Java Druid/JDBC/Undo 对照通过，原 48 项矩阵另回归 192 笔；各 899 passed / 424 ignored、严格 Clippy 与隔离准入移除反例通过。完整 SQL 和生产门禁继续开放。


[有界 CASE 表达式](docs/phase-2/evidence/mysql-case-expressions/README.md)新增简单/搜索 CASE 的 SET/WHERE 支持，保持原绑定、预算、镜像、锁和 Undo/SHA。双 Rust 共 64 笔原 TC 提交/补偿与原 Java Druid/JDBC/Undo 对照通过；各 904 passed / 424 ignored、五包严格 Clippy 及隔离移除 CASE 反例通过。完整 SQL 和生产门禁继续。


[RM host 数据库 TLS 恢复](docs/phase-2/evidence/mysql-rm-host-database-tls/README.md)通过双 Rust、提交/补偿四笔原 TC 事务与十项真实身份拒绝。MySQL 强制 TLS 1.3/X509，原 TC JDBC 校验数据库身份；原字节恢复后同 PID/分支完成。各 904 passed / 425 ignored、严格 Clippy 通过；完整生产和后续阶段继续。


[宿主数据库就绪门禁](docs/phase-2/evidence/mysql-rm-host-health/README.md)现以有期限后台绑定采样组合原 TC 登记与排空状态；真实绑定错误、撤权和 MySQL 重启驱动同 PID 的 503/200，live 保持 200。双版本 20 个进程场景、四笔重跑 TLS 接管、各 911 passed / 425 ignored、严格检查和移除依赖门禁反例通过。完整生产门禁和后续阶段继续。


[批量自增实际键发现](docs/phase-2/evidence/mysql-auto-increment/batch_readme.md)已支持 2–1024 行及混合显式/生成主键，保留原回执，不推算连续 ID。双版本 104 笔原 TC 提交/补偿、并发外部键排除、原 Java Undo/SHA/锁/帧、各 912 passed / 426 ignored、严格 Clippy 与当前读隔离反例通过。完整 SQL/ORM/写入器和生产及后续阶段继续。
