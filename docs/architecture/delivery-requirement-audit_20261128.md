# 全计划当前状态核对（2026-11-28）

2026-12-11 Phase5 JavaTCC响应丢失后TC强杀：[双GNU原库恢复](../phase-5/java250-tcc-tc-crash-guide.md)各两次真实SIGKILL／137，同容器新内核PID与原JavaPID持续；原TM决议均原RPCtimeout未知结果，原SDK60秒首次重连保持。十阶段RR核对离线原元数据／业务不变、原分支与上下文字节、首次四个同事务和重复Fence只读事务；最终提交修订29／12尝试、回滚13／4尝试、42回执／93／200／零残留。68反例、329输入／223依赖／310原源码／75模块／GNU604来源及清理通过，首两次夹具时序失败保留。生产／依赖／SDK／Undo未改、工作区未重跑；Java／数据库同时故障、空回滚／悬挂及完整Phase5–7仍开放。

2026-12-11 Phase5 JavaTCC已执行响应丢失：[双GNU原Fence重试](../phase-5/java250-tcc-response-loss-guide.md)在每版原Confirm／Cancel已提交后各丢弃首次成功响应，同连接原分支真实重试；八阶段RR核对TC修订3→4→6→9、持久attempt1、最终93／200／18回执／零残留。原交付字节、原上下文、四个业务同事务与两个重复Fence只读事务、56反例及329输入／223依赖／310原源码／75模块／GNU604来源和六容器清理通过。生产／依赖／SDK／Undo不改，完整工作区未重跑；空回滚／悬挂／跨进程故障及完整Phase5–7仍开放。

2026-12-11 Phase5 Java TCC：[双GNU原代理与Fence现场](../phase-5/java250-tcc-interop-guide.md)完成原Try／Confirm／Cancel与延迟中文receipt持久／回调。实际原Java默认AT报告拒绝经窄TC兼容修复，仍按原类型／资源／拥有者／当前登记目录授权；双RED／GREEN每版6接受16拒绝。原SDK每版12调用／10合并／4同事务、修订3→7／最终93／200／14回执／零残留，329输入／223依赖／310原客户端源码／75模块／GNU604来源及42离线反例核验。双工作区971／981 PASS、GNU32实际数据库场景／4次PID1信号与清理通过；生产仅该兼容修改，SDK／Undo／公开API不改。正常Fence不证明重复／空回滚／悬挂／宕机，完整Phase5–7保持开放。

2026-12-11 Phase5 Java XA：[双GNU Rust1.99/1.85原SDK现场](../phase-5/java250-xa-interop-guide.md)每版两原XID/分支完成XA提交/回滚；原格式9752与独立gtrid/bqual、阶段一不可见、原回调/实际SQL/四阶段RR及最终93/200/各12回执/零残留核验。每版324输入、217依赖/219客户端源码/74原模块及GNU602制品复核，38项离线反例含交换两原XID合并决议、清理回归和六容器清理通过，独立审查缺口修正后无阻断。Java XA原Registered/修订2→6语义保留，生产/依赖版本不变；JavaTCC、XA宕机/数据库恢复与完整Phase5–7保持开放。

2026-12-11 Phase5 Go TCC：[双GNU Rust1.99/1.85原代理现场](../phase-5/go-tcc-interop-guide.md)补齐正常Try/Confirm/Cancel，原延迟报告新增中文receipt经TC原字节持久/回调；每版四个Fence/动作/业务同事务，Fence1→2/3、业务93/200、终态9/11/各14回执/零残留已核验。340执行输入/845原文件/仅两运输候选/GNU602来源、38项离线反例、清理回归及最终六容器清理通过，独立审查无阻断。生产与依赖未改，初步现场按原来源保留；未把WithFence正常路径等同所有回调幂等，重复/空回滚/悬挂/宕机、Java TCC/XA与Phase5–7仍开放。

2026-12-11 Phase5 Go XA正常模式：[双GNU Rust1.99/1.85原驱动现场](../phase-5/go-xa-interop-guide.md)每版两个原XID/分支完成XA两阶段提交/回滚，原XA RECOVER标识、阶段一不可见、阶段二93/200、原帧/物理SQL/六阶段RR快照及最终14回执/零残留已核验。各339执行输入、845原文件及仅两运输候选差异、GNU602来源、32项离线反例、清理回归及六容器清理通过，独立审查无阻断。XA源码/Rust生产/依赖不变，历史运输测试复用不冒充新执行；XA恢复、TCC、Java XA及完整Phase5–7保持开放。

2026-12-11 Phase 5 提交确认丢失后的冷进程超时恢复：[四组真实原SDK/TC现场](../phase-5/go-at-commit-ack-timeout-guide.md)验证双GNU Rust1.99/1.85中，原SDK未发TM决议即死亡，新RM由TC真实20秒超时任务接管。0009候选从原Undo补偿到200/Undo0，父候选仍193/Undo1，均TC状态13；六阶段RR快照、原COMMIT/OK、PID/登记通道映射、原调度/墙钟、82项离线反例、新runner清理回归及十二容器清理已核验。340/346执行输入与602输入GNU来源复核，生产/补丁/Undo格式未改、工作区测试未重跑；数据库/TC同时故障、完整SDK与Phase5–7继续开放。

2026-12-11 Phase 5 本地提交确认丢失：[实际原 COMMIT/OK 及候选核验](../phase-5/go-at-commit-ack-loss-guide.md)完成双 GNU Rust 1.99/1.85 四组对照：原 Go 错报明确失败使 TC 状态 11 而金额仍 193/Undo 1；0009 候选保留未知分支，由原 TM 回滚完成原 Undo 补偿至 200/Undo 0。当前 346/340 个执行输入、原 845 文件及累计四文件差异、602 输入 GNU 制品、实际 RED/GREEN 与十个 PASS 条目、50 项离线反例、六项清理回归及十二容器清理已核验。保留原错误/Undo/依赖，Rust 生产不变；完整工作区本次未重跑，完整 SDK、Phase 5–7 与全计划保持开放。

2026-12-11 Phase 5 Go AT：[补偿UPDATE执行中RM宕机](../phase-5/go-at-rm-inflight-rollback-guide.md)完成双GNU Rust1.99/1.85。TC/MySQL持续运行，以自有测试触发器/命名锁确认原反向UPDATE已执行等待、订单/Undo授予行锁属于同一事务，再强退Windows共享TM/RM。旧数据库线程消失后业务仍193、Undo/context原字节保持；新进程由原数据源登记接续原分支，锁定Undo读取、一次补偿/删除同事务COMMIT，最终订单100/200、Undo=0、TC11且分支/锁清零。SQL明确区分两次尝试：旧线程无COMMIT/删除，新线程一次提交；无GlobalFinished。活跃TC检查点使用单观察事务RR一致性快照，派生文件与原输出核对。每版十六项离线反例、五runner实际finally AST模拟清理、独立审查通过；339执行输入、845原SDK既有两差异、GNU602构建输入复核，双版两旧SDK强退/两新SDK正常退出/两blocker释放/六容器清理，TC从未重启。首个错误SELECT等待探针及触发器1064失败均保留。Rust生产/依赖/SDK候选不变，既有25项SDK证明复用非重跑。COMMIT确认丢失、DB故障、更多SQL/gRPC、完整SDK及Phase5–7/全计划继续开放。

2026-12-11 Phase 5 Go AT：[新 RM 读取未补偿原 Undo](../phase-5/go-at-rm-pending-undo-guide.md)完成双 GNU Rust 1.99/1.85。原二阶段请求扣留未送达、旧 SDK 强退及 Linux TC SIGKILL 后，新 Go 进程从同库原 log_status=0 Undo 执行 FOR UPDATE 读取、一次反向补偿及 Undo 删除，三者同一新连接/事务 COMMIT；原一阶段 Undo/context 字节及业务93/193在崩溃时保持，最终93/200、总Undo=0、无GlobalFinished、TC分支/锁清零。四进程/四连接/原XID分支一一绑定，恢复进程无Begin或新分支。SDK退出触发TC先持久可重试状态的真实时序保留，修正固定崩溃版本4的校验器假设而非修改TC。每版十七项离线反例、四runner的实际finally AST模拟停止回归、独立审查通过；339执行输入、845原SDK中既有两候选差异、GNU602构建输入复核，双版四次TC强杀/四旧SDK强退/四新SDK正常退出/六容器清理。Rust生产/依赖/持久格式/SDK候选不变，既有25项目标回归证明复用非重跑。独立RM/DB故障、补偿中断、COMMIT确认丢失、更多SQL/gRPC、完整SDK与Phase5–7/全计划继续开放。

2026-12-11 Phase 5 Go AT：[TC 与共享 TM/RM 冷进程恢复](../phase-5/go-at-rm-process-restart-guide.md)完成原二阶段已执行/响应丢失后的双 GNU Rust 1.99/1.85 现场。每版四个不同 Go PID、四条登记连接，旧 Windows SDK 强制退出、同 Linux TC 容器 SIGKILL/重启后，新进程仅初始化原 SDK/打开数据源并查询原 XID，原分支重放完成；不还原旧内存、不重新 Begin。每版实际四回调、两旧响应丢弃、两新响应交付，业务93/200、一次补偿、原 GlobalFinished 保留、TC分支/锁清零。十五项离线反例通过，进程/连接/XID 映射审查缺口先红后绿并复查；三runner的实际finally AST模拟停止回归通过。每版339执行输入、845原SDK文件中既有两候选差异、GNU602构建输入复核；双版四次TC SIGKILL/四旧SDK强退/四新SDK正常退出/六容器清理。Rust生产/依赖/持久格式/SDK候选不变，既有25项目标回归证明复用非重跑。新RM读取尚未补偿Undo、独立RM/DB故障、更多SQL/gRPC、完整SDK及Phase5–7/全计划继续开放。

2026-12-11 Phase 5 Go AT：[二阶段已执行但响应丢失](../phase-5/go-at-response-loss-guide.md)完成双 GNU Rust 1.99/1.85 真实联试。每版原成功响应已捕获而未送达，强杀前业务/Undo 清理已完成且 TC 分支/锁仍在；同容器重启、同 Go RM 原分支重放，四次回调中的两个旧响应丢弃、两个新响应交付，原业务补偿仅一次。重复回滚精确保留 Go 原生 log_status=1 GlobalFinished（{} 内容），不人工删除防悬挂记录；最终 active Undo=0、TC 分支/锁清零、状态 9/11。每版十一项离线证据反例通过，校验器 kind/重复补偿遗漏的红灯保留。独立审查修复新旧 runner 的源码漂移跳过清理问题，实际 finally AST 隔离测试先红后绿（模拟停止钩子）；修复后双场景×双版本实际重跑、每组339输入/五次桥接连接、共八次 SIGKILL/十二容器清理独立核验。Rust 生产/Cargo/持久格式及既有两份 Go 候选未改，既有25项SDK证明复用而非重跑。原SDK错误/API、mTLS桥接、未覆盖故障/SQL/gRPC、完整SDK及 Phase 5–7/全计划继续开放。

2026-12-11 Phase 5 Go AT：[TC 强杀恢复及 EOF 重连候选](../phase-5/go-at-tc-crash-guide.md)完成最终双 GNU Rust 1.99/1.85 联试。每版同一 Go RM 进程、原 XID/分支经两次 Linux PID 1 SIGKILL/同容器重启继续完成，实际旧回调未送达、新连接自动登记，业务提交/补偿及最终零 Undo/分支/锁均独立核验。0007 基线真实 EOF 红灯、修订 0008 绿灯，25 项目标回归和每版八项离线证据反例通过；每版最终仅五次桥接连接。初版 1,799 次连接风暴、节奏保护红灯及输入变化拒绝现场全部保留。845 原 Go 文件仅两个候选文件改变，依赖保持；每版 339 执行输入与复用 GNU 602 构建输入复核，四次 SIGKILL、六容器清理。Rust 生产/Cargo/持久格式未改，未重复完整工作区；原 TM 超时/业务错误身份丢失仍按原样记录。未修改原上游、RM/DB 同时崩溃、回调响应丢失、更多 SQL/gRPC、完整 SDK 与 Phase 6–7 均未完成，全计划保持开放。

2026-12-11 Phase 5 Go AT：[真实 SQL 与独立心跳候选](../phase-5/go-rm-at-interop-guide.md)已保留原上游自然失败：TC 已提交/返回成功，PONG 与业务编号冲突使原 Go TM 超时；确定性测试原源红灯、仅应用 0007 后绿灯。候选仅改一个 Getty 心跳处理文件，不改 Rust、编解码、原驱动/Undo 或 0001–0006。双 Rust 1.99/1.85 候选各两个 XID/十调用/二回调，提交 100→93→93、回滚 200→193→200；实际 MySQL 线程证明 UPDATE 与 Undo INSERT 同事务及同连接复用，原反向 UPDATE、版本 3→7、十四回执和零残留独立核验。各 333 输入、845 原文件中恰好一处补丁、原模块清单和六项离线反例核验通过；最终两套及本轮九次 AT 运行容器清理。SDK 配置报告 false 与实际两次报告分开记录，原 context 顺序合法变化不被改写。Rust/Cargo/Java Undo 格式不变，旧十 SDK/矩阵来源复核后复用，未声称本轮重跑。原 Go 上游未修复，候选不能计为未修改 SDK 全过；gRPC、更多 SQL/资源、真实 Go 故障恢复及完整 SDK、Phase 5–7 和全计划继续开放。

2026-12-11 Phase 5 共享身份：[显式 TM/RM 联合授权](../phase-5/tc-shared-identity-guide.md)已新增 RM 凭据 with_tm_role 与宿主可选 allow_tm（默认 false），完整身份不可换绑，TM/资源分别登记后激活。原生多资源/双向顺序/旧凭据拒绝/路由代际清理通过；原 Go 双版同通道 TM/RM identified=true，原 AT 驱动实际读取 100，未应用兼容候选。双 Windows 28 / 双 GNU 30 项真实 MySQL、十组 SDK、四次 PID 1 信号、两次强杀恢复及 88 容器清理独立核验；矩阵来源 602/364 与最终源码一致。工作区默认各 971 passed / 293 ignored，TLS 各 981 passed / 296 ignored；服务端/传输双配置严格 Clippy 与格式检查通过。旧配置、公开角色枚举、Java/Go TM 及原 Java RM 回归保持，Cargo/持久格式不变。配置行为红灯与最初夹具预算误设失败均保留，后者不算产品缺陷红灯。完整 Go AT 提交/Undo/二阶段补偿、更多故障/状态、完整 SDK及 Phase 5–7 继续开放，全计划未完成。

2026-12-11 Phase 5 原 Go RM：[共享通道失败基线](../phase-5/go-rm-shared-channel-guide.md)已由双 Rust 1.99/1.85 实际复现：同通道 TM identified=true 后，原 seata-at-mysql 驱动登记 RM 收到 identified=false，原 sql.Open 仍返回 nil。两份现有合法证书凭据具有独立稳定实例，TC 按原不可换绑约束拒绝；原 RM 失败处理返回 nil 的上游行为已记录。每版四原帧、323 执行输入、845 原文件/714 Go 与模块文件、模块校验和及二进制核验通过；独立 SQL 零全局/分支/锁/回执，业务初值 100，原驱动 SELECT VERSION() 已观察。双版各四项离线证据反例拒绝，两个容器清理。生产/Cargo/持久格式未改，不重复声称工作区回归；这组 PASS 是拒绝复现成功，Go RM 业务 AT、共享身份授权、完整 SDK、Phase 5–7 和全计划继续开放。

2026-12-11 Phase 5 原 Go TM：[原异步注册与 TM 联试](../phase-5/go-native-registration-guide.md)双 Rust 1.99/1.85 各完成原注册、两个 XID、六次 TM 调用与六条回执，原 Go 845 文件/714 Go 与模块文件保持原字节，兼容候选未应用。仅开放 TM/RM 注册消息对的 oneway 回复，普通事务 oneway、身份换绑及越权仍拒绝。双 Windows 26 / 双 GNU 28 项真实 MySQL、八组 Go/Java SDK、四次 PID 1 信号、两次 TC 强杀恢复及 82 容器清理已独立核验；600/362 个矩阵输入及各 SDK 输入与最终源码一致。默认工作区各 970 passed / 292 ignored，TLS 各 979 passed / 295 ignored，目标双配置 strict/fmt 通过；固定时间八线程测试复现并修复原夹具目录碰撞，失败现场保留。rbatis 业务适配保持，TC 仍用 SQLx，未进行全面选型比较。显式 TLS 桥接/注册完成屏障不是原 SDK 原生 TLS或所有默认时序验证；Go RM/共享通道、完整 SDK、历史升级及 Phase 6–7 继续开放，全计划未完成。

2026-12-01 Phase 5 原 Java RM：[原 RM/AT/MySQL 实际闭环](../phase-5/java250-rm-interop-guide.md)双 Rust 1.99/1.85 中，原 RM/DataSource/Undo/handler 对真实数据库完成十次客户端调用和两个二阶段回调；业务提交 100→93→93，回滚 200→193→200；TC 版本 3→7，最终各十四回执和零 Undo/分支/锁。321 执行输入、74 原模块文件、219 原客户端来源及实际 217 JAR 独立核验，四项离线校验器错误反例拒绝，两个最终数据库容器清理。Rust 生产源/Cargo 依赖/持久格式未改。上轮 TM 的 JAR 计数已更正为 212（234 为多个服务去重名称总数）。该现场是 V5_HOST，不代表原 JUnit 全量迁移；现有 SQLParser 台账 14 IMPLEMENTED/5 PARTIAL/12 MISSING 保持。原 Java RM 实际崩溃恢复、多资源/端点、更多 SQL/模式、Go、完整协议与 Phase 6–7 继续开放，全计划未完成。

2026-12-01 Phase 5 原 Java TM：[默认合并网络联试](../phase-5/java250-tm-interop-guide.md)补齐原 Java 2.5 oneway MergedWarp/匹配 MergeResult 执行。双 Rust × 双配置四组各十 XID/三十原 SDK 调用，默认合并实际八子请求帧，原名称/XID/父子编号/SQL 终态/版本/SHA/回执独立核验；212 个运行时 JAR 与固定发行归档相同。双 Windows 24 / 双 GNU 26 项真实 MySQL、四次 PID 1 信号、两次 TC 强杀恢复及 74 容器清理通过；来源 598/360/各组 318，工作区默认各 968 passed / 291 ignored、TLS 各 976 passed / 294 ignored，目标 strict/fmt 通过。工作区逐包 fmt 保留三个未改动包的既有差异，不冒充全绿。显式回环到 mTLS 桥接不是 Java SDK 原生 TLS；原 Java RM/SQL、Go、批次中途未知结果专项故障、完整协议/多端点和 Phase 6–7 继续开放，全计划未完成。

2026-12-01 Phase 5 证书授权：[显式叶证书注册模式](../phase-5/tc-certificate-auth-guide.md)补充 for_certificate 与严格互斥 JSON 配置，从同一已验证握手取叶证书 SHA，保持旧共享秘密 API/配置；错误叶证书（两个 CA 均受信）、身份/资源、明文和秘密绕过均拒绝。双 Windows 22 / 双 GNU 24 项真实 MySQL 用例、四次 PID 1 信号及两次强杀恢复回归通过；Windows 新场景独立 SQL 每版两个终态（6/6）、12 元数据/4 发号回执、零分支/锁；GNU 强杀终态每版 6 回执/一次尝试。595/357 来源及 65 GNU/Windows 容器清理核验通过；Windows 工作区默认各 965 passed / 290 ignored、TLS 各 973 passed / 293 ignored，GNU 各 13 passed / 12 ignored（数据库另行执行），strict/fmt 通过。原 Java 2.5 四份注册源核对，未执行 Java/Go SDK 网络，未实现 Java V4 签名；该增量是互操作前置能力。客户端/RM/依赖及持久格式未改，完整 SDK/协议/资源、历史升级及 Phase 6–7 仍开放，全计划未完成。

2026-12-01 Phase 5 GNU 宿主：[Linux 实际信号与强杀恢复](../phase-5/README.md#gnu-linux-宿主与强杀恢复增量)双 GNU 22 项真实 MySQL 用例、两版各 16 默认测试可执行文件（11 passed / 11 ignored，ignored 另行实际执行）及目标 strict 通过。原决议/分支/锁持久后实际 SIGKILL TC，原 TM 报原 XID UnknownOutcome，同库重启由原 RM 日志完成同一分支，资源各执行一次；独立 SQL 终态版本/回执为 8/8 与 6/6，尝试 2/1，零残留分支/锁，两份 202 字节日志独立重开 Completed。子进程及容器 PID 1 的 SIGINT/SIGTERM 通过，四次 PID 1 clean exit；GNU 59 个容器按 owner/镜像清理。591 GNU/353 Windows 来源核验通过；Windows 双版真实宿主回归、工作区默认各 964 passed / 290 ignored、TLS 各 971 passed / 292 ignored、strict/fmt 通过。只改测试适配与验收工具，生产源/依赖未变。固定 Ubuntu/计数资源，不冒充真实 SQL、RM 同时崩溃、元数据丢 ACK或生产远程发布；Java/Go、完整协议/模式、历史升级及 Phase 6–7 仍开放，全计划未完成。

2026-12-01 Phase 5 进程宿主：[独立 seata-server 入口](../phase-5/tc-host-guide.md)提供 check、仅空库 migrate-fresh 和无 DDL 的 run，监督 mTLS 监听、原目录后台恢复、静态错误及有界停止。双版本二十项真实 MySQL 用例通过，实际进程验证初始化/错误版本/重复拒绝、正式 TLS TM/RM、后台超时回滚、同库重开发号、调度表故障失败退出及恢复原任务后再启停。独立 SQL 每版核对三全局（6/6/3）、15 元数据回执、5 发号回执、三关闭任务/一次超时尝试、宿主指纹及十张 InnoDB 表；零残留分支/锁，352 来源及容器清理通过。默认工作区各 964 passed / 290 ignored、TLS 各 971 passed / 292 ignored，strict/fmt 通过。旧客户端/RM/补丁及依赖版本/边未变。实际 Windows 本机进程/计数资源夹具，不冒充真实业务 SQL、远程生产发布或 Unix 信号验收；Java/Go、Linux、数据库 TLS/窄授权、历史迁移、强杀恢复及 Phase 6–7 仍开放，全计划未完成。

2026-12-01 Phase 5 mTLS 接入：[TC 服务端 TLS 1.3 双向认证](../phase-5/README.md#tc-mtls-服务端增量)新增有界材料、强制客户端证书、无明文回退、无会话恢复、握手期限/停止以及 TLS 专用地址配置。双版本十八项真实 MySQL 用例验证错误证书/明文/版本/停滞握手零发号、应用秘密仍必需，正式 TM/RM 加密回调及两种终态。独立 SQL 每版核对两全局（版本 6/6）、12 元数据回执、4 发号回执、两关闭任务、零分支/锁；重开日志两个 Completed。335 来源和容器清理通过；默认工作区各 964 passed / 290 ignored、TLS 各 967 passed / 291 ignored，两种模式 strict/fmt 通过。实际网络仅本机回环，非回环仅配置准入；远程部署、证书运维、Java/Go 联试、完整协议/模式、历史迁移、进程故障及 Phase 6–7 仍开放，全计划未完成。

2026-12-01 Phase 5 原生请求服务：[显式身份与持久发号](../phase-5/README.md#tc-原生请求服务增量)已连接正式 TM Begin、RM Register/Report/LockQuery、TM Commit/Rollback/Status，使用原存储/锁/恢复核心；跨角色/应用/组/资源及重复 wire ID 拒绝，报告 None 保留 Java 清空语义。双版本十六项实际 MySQL 用例通过，独立 SQL 每版核对三全局（版本 7/6/3）、16 元数据回执、7 发号回执、三关闭任务、零剩余分支/锁；原 RM 日志重开两个 Completed。331 来源与容器清理核验通过；工作区各 964 passed / 290 ignored、strict/fmt 通过。仅回环 TCP/显式固定凭据/计数资源夹具；不冒充 TC mTLS、Java 认证插件或真实业务 SQL。旧客户端/RM/补丁未改。完整监听部署、Java/Go 联试、合并消息、历史编号/任务/锁升级、完整重试语义与故障注入及 Phase 6–7 仍开放，全计划未完成。

2026-12-01 Phase 5 RM 入站网络：[原身份回调目录](../phase-5/README.md)新增 accepted TCP/双向流接管与有界 client/resource/type 路由、代际替换/清理；在途请求不随替换迁移。正式 ResourceManager 主动连入并完成报告、TC 持久提交/回滚、RM 日志幂等/改写拒绝和失去路由后的原身份恢复。双版本十四项真实 MySQL 用例、六项新 TCP/路由测试通过，独立 SQL 每版核对三全局/21 回执/零残留分支与锁；两版 596 字节 RM 日志相同，独立重开三 Completed，251 来源/容器清理核验通过。工作区各 963 passed / 289 ignored、传输 TLS 各 107 passed / 5 ignored，strict/fmt 通过。只新增传输接管入口，旧收发逻辑保留，服务端增加 RM dev 依赖。注册/报告由验收宿主处理，业务适配器为明确夹具，不冒充 TM Begin/真实 SQL；生产注册认证、持久发号、请求分发、TC mTLS/跨应用授权、多语言及完整 Phase 5–7 仍开放，全计划未完成。

2026-12-01 Phase 5 调度核心：[持久重试与超时](../phase-5/README.md)已与原全局/版本/回执同事务提交任务，提供严格超时 CAS、原 XID 的持久退避/预算、有界并发和数据库时钟后台运行/停止。预算耗尽仅挂起，不伪造业务终态。双版本十二项真实 MySQL 回归及原生 TCP 夹具验证边界、独立重开、并发、取消、提交竞争、停止排空、损坏错误返回宿主和恢复原字节后继续；独立 SQL 每版本核对 11 任务/11 全局/64 回执/4 保留分支与锁，190 来源与容器清理通过。工作区各 957 passed / 288 ignored、strict/fmt 通过；旧客户端/RM/依赖未变。旧库任务/锁回填、运维恢复、完整 Java 重试时长语义、进程杀死/引擎元数据丢 ACK、独立 TC 网络与多语言联试及 Phase 6–7 仍开放，全计划未完成。

2026-12-01 Phase 5 恢复核心：[持久二阶段恢复增量](../phase-5/README.md)新增原生调用、提交正序/回滚逆序、持久结果/锁清理和重试/失败/停止边界；禁止二阶段后登记新参与者。双版本十项实际 MySQL 用例及受控原生 TCP 验证正逆序、独立重开、错误响应身份/前缀、不可重试保留、已完成标记、超时、互斥取消和在途版本冲突；179 个来源与独立 SQL/容器清理核验通过。实际复现并修复共享锁升级 1213 与单槽元数据池占用问题。工作区各 956 passed / 287 ignored，目标 strict/fmt 通过。原客户端/RM 未改，仅增加 TC 对既有 transport 的依赖。引擎级元数据丢 COMMIT ACK、真实进程杀死恢复、完整模式/状态审计、调度/超时管理、独立 TC 网络及 Java/Go/Rust 联试仍开放，完整 Phase 5–7 和全计划未完成。

2026-12-01 Phase 5 锁管理：[TC 全局行锁增量](../phase-5/README.md)已将 AT 全部行锁、分支、版本和回执纳入同一 MySQL 事务。双工具链八项真实 MySQL 场景覆盖部分取锁后冲突回滚、同 XID 多分支声明、资源隔离、错误释放、重开、改写拒绝、孤儿声明阻止删除以及实际 AT COMMIT 响应丢失后的原凭据协调。独立 SQL 验证每版本 6 锁/6 声明/4 分支/24 回执，97 执行来源与原字节一致，容器清理通过。目标 strict/default 通过；本轮仅变更 TC 模块，依赖及既有客户端/RM 未变，完整工作区沿用 `6574d96fe` 基线。Java 回滚锁 fail-fast、历史 AT 升级、完整锁/会话能力审计、恢复引擎、调度和独立 TC 网络联试仍开放；全计划未完成。

2026-12-01 Phase 5 实施：[独立 TC MySQL 会话存储](../phase-5/README.md)已新增真实生产模块，包含会话、摘要、版本及回执同事务提交、身份约束、删除墓碑、精确条件/恢复查询，以及 COMMIT 响应丢失后的原凭据协调。双 Rust 1.99/1.85 四项实际 MySQL 用例通过；默认完整工作区各 956 passed / 284 ignored，目标严格 Clippy 和格式检查通过；最终执行源码/独立 SQL/清理核验见所链接现场。rbatis 业务适配保留，TC 本次使用 SQLx，未声称完成两者全面比较。旧客户端/RM/补丁未改，历史固定来源门禁仍对应其原提交，不用旧生产文件总数阻止实际 Phase 5 开发。完整 Session Store 审计、锁、恢复引擎、重试/超时调度、独立 TC 网络及三语言客户端联试尚未完成；Phase 5、Phase 6–7 与全计划保持开放。

2026-11-30 驱动配置门禁：[正式 MySQL SDK](../phase-2/evidence/mysql-driver-profile/README.md)现在编译期要求维护认证配置 1，缺失标识和错误版本分别因 E0425/E0080 拒绝。双 Rust 默认/扩展十二项外部矩阵四通过八拒绝，其他五项补丁保持不变；完整工作区各 927 passed / 433 ignored、MySQL 严格/default 检查通过。原认证函数/Cargo 声明及去掉新增 const 后的 Options/驱动库文件与基线一致。源码提交后重新完成[四配置 SDK 导出/搬迁、冷认证与错误密码](../phase-2/evidence/sdk-consumer/README.md)。标识不是来源签名，根 patch 不自动继承；完整发布/生产/写入器、Linux 和后续阶段仍开放。

2026-11-30 独立消费者交付：[SDK 导出与应用根模板](../phase-2/sdk-consumer-guide.md)已提供原源码/迁移/许可证、可复现 ZIP、完整摘要及明确的六项根 patch。真实无 patch 的外部应用重新解析出 registry sqlx-mysql/rsa 0.9.10；正式导出搬迁后的四个 Windows 消费者配置在 Rust 1.99/1.85 默认/扩展构建运行通过，实际图均来自包内补丁且无 rsa，既有锁版本组合保留。四次新账号冷认证、四次 1045、两次默认 COMMIT 编译拒绝及显式开启通过，九项封装测试与独立 Git blob/ZIP/运行核验通过。[现场](../phase-2/evidence/sdk-consumer/README.md)。未改 SDK 事务实现、未重复全工作区；普通子依赖自动继承、公开发布、Linux、完整生产/写入器及后续阶段继续原门禁。

2026-11-30 HTTP 数据库串联：[正式 API 与原 Java HTTP/RM 现场](../phase-2/evidence/java-rust-http-global/README.md)已通过双 Rust 的 16 笔事务、28 个分支。Java 不从文件或启动配置取得身份；实际 HTTP 请求的 TX_XID 绑定原 RootContext，原 DataSourceProxy/RM 参与同一原 TC XID。四次两个本地分支均已提交而原 200 被截留后，Rust 收到零字节、不重发业务，原 TC 补偿双方。HTTP/TC 内核 PID、原字节/Undo/Java parser、SHA/终态/独立 SQL 及八项离线证据反例通过；目标 strict/default 通过。生产代码未变，全工作区未重复，继承 45feb1c6c 的 927/432 基线。完整生产 RPC/部署、全部写入器、公开 COMMIT 与后续阶段保持开放。

2026-11-30 HTTP: 原架构 P0「跨 Rust/Java RPC 传播」新增正式 TM 的 HTTP AT 文本适配器、独立错误类型和[接入说明](../phase-2/http-xid-propagation-guide.md)。双版本真实 JDK HTTP 往返各四次，固定原 Java 拦截器执行绑定与清理；正式 TM 的 TCP 断言证明跨请求后仅保留 Participant。重复头、旧身份残留、无头继承外层身份三类真实代码反例各在双版本被运行断言拒绝。完整工作区各 927 passed / 432 ignored、TM 严格 Clippy 与默认功能测试通过，见[现场](../phase-2/evidence/http-xid-propagation/README.md)。本项没有执行新 TC/数据库事务，不能将独立 HTTP 与数据库现场拼接宣称业务全链路完成；框架自动配置、完整生产 RPC/写入器、WP05/WP07、公开 COMMIT 与 Phase 5–7 保持开放。

2026-11-30 跨语言同全局补证：[原 Java 与正式 Rust 同 XID](../phase-2/evidence/java-rust-same-global/README.md)已通过双工具链 12 笔原全局事务、20 个真实分支。同资源同一行的连续修改、不同 schema 的两个资源、整体提交/逆序补偿及 Java 实际 1062 后的全局回滚均通过；原 Java 报告的空资源字段与状态码保持原语义。原包/内核 PID、独立 SQL、两类 Undo、Rust SHA/终态及八项离线证据反例通过。生产源码未变，目标 strict/default 检查通过；文件传递不代替生产 RPC 或全部写入器验收，完整 V1 与 Phase 5–7 仍开放。

2026-11-30 排序限行增量：[单表 UPDATE/DELETE ORDER/LIMIT](../phase-2/evidence/mysql-dml-selection/README.md)已保留原选择、SET/WHERE/LIMIT 参数顺序、真实完整主键全序、零匹配和后镜像身份顺序。双 Rust 的 64 笔原 TC 提交/补偿、原 Java Druid 参数化选行/JDBC/Undo/SHA/锁/终态以及复合主键和限定关键字列组件通过；各 921 passed / 430 ignored。真实改变排序但影响行数仍为 2 的错误镜像与丢弃限行的无镜像保护共四项源码反例通过。没有关闭完整 SQL/源测试迁移、全部写入器、生产运维或 Phase 5–7；正常业务 COMMIT 门禁保持。

2026-11-30 增量：[显式权限健康](../phase-2/evidence/mysql-rm-host-access-health/README.md)已补齐声明业务清单的宿主权限采样。原 MySQL 只 Prepare 固定 DML；双版本 64 表、撤权和真实 MDL 取消/超时无副作用通过。正常 X509 分离账号宿主的 28 项 HTTP 503/200、四笔原 TC 改写 Undo 拒绝/原字节及授权恢复、同 PID/原分支完成通过；内核 TCP PID 严格核验首/次宿主的重连代际。各 916 passed / 429 ignored，严格检查、两个真实源码门禁反例和十二项离线证据反例通过。原默认绑定健康兼容；业务清单完整性、全部写入器、Linux/长期负载、完整 SQL/ORM、证书运维及完整 V1/Phase 5–7 仍开放。

[分离部署授权与回调撤权恢复](../phase-2/evidence/mysql-rm-host-privileges/README.md)已交付写入器、独立 RM 宿主及锁定元数据定义者的显式 SQL 模板。运行账号无需 ALL/PROCESS/TRIGGER/REFERENCES 或永久 DDL，绑定只读、Undo 不可改写、宿主摘要/见证和提交尝试表受限。固定原 TC/MySQL、实际 X509/TLS 1.3 的双 Rust 四笔事务、50 项真实权限拒绝及隐藏约束/原生 CRUD 通过；撤销次宿主 Undo DELETE 后实际 1142 且业务/Undo/终态不推进，恢复权限后同 PID 同分支完成。原 Java Undo、SHA、锁、逐连接内核 PID 与原回调核验通过；各 912 passed / 428 ignored、严格检查及十二项重算摘要后的证据反例通过。业务 DML 凭据仍属于信任域，全部写入器封闭、权限健康探针、证书生命周期/Linux/长负载、完整 WP05/WP07 与 Phase 5–7 保持开放。

[原生 ORM 批量与分块回执验收](../phase-2/evidence/rbatis-batches/README.md)已完成 rbatis `insert_batch` 和 SeaORM `insert_many.exec`/`exec_without_returning` 的双 Rust 1.99/1.85 原 TC 提交及补偿，共 56 笔。全部生成、混合显式键、首行缺省列、六行分三块、完整精确值、同分支三个 Undo/SHA/精确锁及原 Java parser 通过；真实第二块 1062 后原事务毒化并回滚、历史数量不变。分块原回执 101/115/129 与最后一行 136 分别核验，rbatis 聚合返回 129；原生零 Decimal 显示 `0` 单独记录，数据库和 Java Undo 的 scale 4 继续严格检查。各 912 passed / 428 ignored，四包严格 Clippy、默认功能及四次隔离原 ID 映射反例通过。完整 ORM/SQL/写入器、WP05/WP07 与 Phase 5–7 仍开放。

范围保持为[原架构计划 Phase 0–7](SEATA_RUST_ARCHITECTURE_PLAN.md)和[V1 WP00–07](../phase-0/v1-implementation-acceptance-checklist.md)。本文件是当前工作树的导航与差距记录，不替换正式需求、不豁免门禁。历史 README 中“尚未接入”的描述必须按对应日期理解，不能据此重复开发已经存在的能力。

当前 Cargo 工作区包含 protocol、transport、tm、rm、at、datasource、db_mysql、sqlparser、test、observability、xa、tcc 以及 orm_seaorm、orm_rbatis 以及 client 十五个正式 crate。未发现 Rust TC 服务端、PostgreSQL、Saga、集群/发现服务或 CLI 的正式工作区成员。不能把参考 Java 服务端、Python 运行器或测试夹具计为这些正式交付。

| 原要求 | 当前源码与权威证据入口 | 未完成或证据不足 |
|---|---|---|
| Phase 0：参考审计与兼容基线 | Phase 0 ledger、状态矩阵、ADR；WP00-P 与 WP01 初期 profile Gate | 完整 WP00-R、原 Go 默认路径差异、外部 Java FILE/RAFT 等问题的完整闭环；候选补丁不等于上游发布已修复。 |
| Phase 1：协议、传输、TM、上下文 | `seata_protocol`、`seata_transport`、`seata_tm`、`seata_client`；WP01–03 组件 Gate | 完整部署及跨版本/语言运行验收继续依赖后续门禁。 |
| Phase 2：RM、MySQL AT、Undo、锁 | `seata_rm`、`seata_at`、`seata_db_mysql`；WP04、WP05 各现场 ledger、WP06 十项及 Undo SHA-256 原事务恢复证据 | 默认有变化 COMMIT 仍关闭；完整 SQL/外部写入器/物理资源域准入及 WP05 总 Gate 尚未关闭。早期“只有识别或内存 Undo”已经不反映当前实现。 |
| Phase 3：恢复、重试、幂等、并发、负载、跨语言 | 已有 AT 恢复/丢响应、TLS、日志/指标、停机、原 Java TC 证据；本轮新增[并发负载契约](../phase-2/at-concurrent-load-contract.md) | 本轮是有限并发现场，不能替代长时负载、生产容量、生产权限/证书/告警/值守及完整跨语言测试。 |
| Phase 4：XA、两阶段、TCC、Fence、空回滚、悬挂 | `mysql_xa_resource_manager.rs`、`mysql_xa_enlisted_transaction.rs`、`mysql_tcc_resource_manager.rs`；[XA 契约](../phase-2/mysql-xa-contract.md)、[TCC 契约](../phase-2/tcc-contract.md)及 `docs/phase-4` 最新 ledger | 正式 XA/TCC 已实现，不应按照早期 native-only ledger 重新创建；完整模式门禁仍需覆盖对应剩余兼容、拓扑、权限、并发和故障要求。 |
| Phase 5：独立 Rust TC | 原计划第七节规定 Session Store、Lock Manager、恢复、重试、超时和三语言客户端 | 当前缺正式实现与验证；遵守原计划“V1 稳定运行后”启动条件，不把 Java TC 复用计作 Rust TC。 |
| Phase 6：集群和基础设施 | 原计划第八节及 Phase 6 | 集群、注册发现、配置中心、多存储、管理 API、完整监控审计均未取得整体实现与验收证据。现有本地指标服务不是 TC 管理服务。 |
| Phase 7：完整生态 | 原模块差异矩阵和 Phase 7 | Saga、PostgreSQL、更多 ORM/RPC、CLI、插件和 Java 2.x 完整功能对照仍未交付。 |

后续执行先推进阻挡 V1 稳定性的真实缺口：对照 WP05 完整 SQL 与所有写入器准入要求补证/修复，再完成 WP07 的部署、安全、长期负载与运维验收。XA/TCC 只为已命名的未闭合要求补工作，不通过无限细分相同故障切点替代上述交付。达到既有 V1 稳定性条件后，按原路线实现 Phase 5–7。每次完成声明须绑定实际源码、运行输入和原始结果；本文件不构成任何总阶段已经完成的声明。

时间类型后续核对：[DATE/TIME/TIMESTAMP 原实现保真契约](../phase-2/mysql-temporal-compatibility-contract.md)记录原读取缺口。TIMESTAMP 已有独立原生身份、显式 UTC 回调与跨进程恢复；DATE/TIME 已新增显式无损装饰器、正式值模型及原 TC 下双 Rust 回调和生产者死亡后恢复。不能继续按早期观察重复开发这些能力。[完整配置准入](../phase-2/mysql-jdbc-profile-admission-contract.md)现有 Rust 原 TC 现场及 Java 原连接数据库探针；后者数据源身份使用替身，完整 Java TC/RM 与严格入口集成、Java RM 时间补偿、所有写入器准入仍待验证，不关闭完整 WP05。

后续已取得[原 Java TC/RM 的严格入口与 DATE/TIME 补偿证据](../phase-2/evidence/java-writer-jdbc-profile-tc/README.md)：六码共十二笔全局事务和六十次错误绑定拒绝，选定精确 DATE/TIME 普通列及主键的原 RM 回调通过。新入口的原 Java 集成不再是未实施项；下一步核对两种语言在同一精确锁键上的混合竞争与准入，继续保留完整 SQL、生产权限/认证、WP07 和 Phase 5–7 的缺口。

精确 DATE/TIME 的[双向混合竞争](../phase-2/mysql-exact-temporal-mixed-lock-contract.md)已取得双 Rust、配置 5/6 的真实原 TC 证据。反向还核验正式已提交阶段一的 checksum 和历史见证、Java 原 RM 的实际补偿及围栏保留。下一步继续对照 WP05 的完整 SQL/写入器要求和 WP07 生产门禁核对实际剩余项；不把选定键的互操作验证等同于全部写入器准入完成。

[首期 SQL 矩阵](../phase-2/evidence/initial-sql-matrix/README.md)现已取得双版本、提交/补偿的 88 笔实际全局事务与原 Java parser 重读证据，关闭对应分类器/明确矩阵项。完整 Java SQL 迁移仍开放。该长时现场还记录原 TC 的 111 单向清理指令；`CallbackHandler` 只接受同步分支回调，下一项具体工作是接入并验收正式 RM 的 Undo 定期清理，继续保留生产权限/认证等门禁。

后续[Undo 定期清理增量](../phase-2/evidence/undo-retention/README.md)已接入正式 RM/MySQL，并通过未修改原 TC 的 180 秒定时任务。双 Rust 各删除 6107 条过期原行，UTC 边界与原 Java 三批删除一致；错误绑定和触发器拒绝、恢复清理及同一连接后续分支回调均有实际证据。双版本全工作区各 831 测试通过、413 忽略。真实权限撤销、批次提交未知结果和生产运维仍开放；不因此关闭 WP05/WP07，更不把本增量算作 Phase 5–7 的实现。

[单表 SQL 别名](../phase-2/mysql-sql-alias-contract.md)现已补齐原 Java 支持的显式/省略 AS、合法限定列及带别名前镜像。扩展 SQL 矩阵在双版本提交/补偿下通过 112 笔真实全局事务，全部 Undo 由原 Java parser 读取，六个新增输入还直接对照原 Druid 识别器。未知前缀、跨 schema、重复赋值和连接仍拒绝。该项不再列为未实现，但 JOIN/子查询等完整 SQL、全部写入器、生产准入及后续阶段仍需继续交付。

原计划要求的独立 SeaORM 层已新增[正式实体 DML 适配](../phase-2/evidence/seaorm-mysql/README.md)，保持原 MySQL 本地事务、Undo、摘要、锁和提交/恢复门槛。双版本十二笔真实 Entity INSERT/UPDATE/DELETE 通过，DECIMAL/二进制/中文 JSON/NULL 全字段及原 Java parser 核验通过；全工作区各 840 通过、414 忽略。当前仍未提供原生 ConnectionTrait、完整读写/模型返回、生成 ID、关联和 2.x，不能标记完整 ORM/生态完成。最新全 lock 审计报告 rsa、time、libsqlite3-sys 三项；当前正常构建未启用后两者，但没有移除或忽略告警，生产安全门禁仍开放。下一步应依据最新上游修复和实际依赖链处理真实安全缺口，继续完整 ORM、SQL 和后续阶段交付。

后续 [RSA 认证处置](../phase-2/evidence/mysql-rsa-auth/README.md)以明确的本地 SQLx 0.8.6 维护补丁替换旧 RSA 依赖，实际图与 lock 不再包含 rsa，Rust 1.85 保留。两版、三种公钥、两种认证插件/TLS 的十八笔正式 AT 事务及八项拒绝通过；真实认证帧、持有连接时 TLS 会话、原子 Undo/SHA 和原 TC 回调均独立核验，工作区各 840 passed / 415 ignored、严格 Clippy 通过。time/SQLite 告警仍保留，未发布消费者不会自动继承根 Cargo patch；发布集成、完整 ORM/SQL、生产运维及后续阶段继续开放。

[原业务语句回执](../phase-2/evidence/mysql-statement-result/README.md)已从 StatementCallback 贯通正式事务和 SeaORM `execute_with_result`，u64 原始影响行数/ID 不经后续会话查询或镜像推算，旧行数接口兼容。底层大整数回执、会话值变更、批量首 ID、错误/回滚，以及双 Rust 十二笔实体原 TC 提交/补偿均实际验证；各 840 passed / 416 ignored、严格 Clippy 通过。本项只是生成主键能力的前置交付，正式自增表/缺省键镜像定位仍拒绝并待实施，原生 ConnectionTrait、完整读写和 Phase 5–7 不变为已完成。

[正式单行自增主键](../phase-2/evidence/mysql-auto-increment/README.md)现已从元数据准入推进到同一原 INSERT 回执定位镜像，保留原 Java Undo 和旧构造兼容。双 Rust、步长 7/偏移 3、十三类输入的 52 笔原 TC 提交/补偿、三个执行前拒绝、属性新增/移除快照拒绝与原 Java parser 均通过；零键补偿恢复及大于 i64 上限的键有实际证据。全工作区各 845 passed / 417 ignored、三个受影响包严格 Clippy 通过。正式单行自增镜像不再列为未实施；生成键批量、全部整数/JDBC 配置认证、原生 ORM 连接/模型/查询等完整范围继续交付，不关闭 WP05/WP07 或后续阶段。

[原生借用式 SeaORM 连接](../phase-2/evidence/seaorm-borrowed/README.md)已实现可选 ConnectionTrait、同原事务有界 RR 查询及真实 Entity 模型插入/更新/删除；释放借用后继续原提交/补偿，不提供独立事务控制。双 Rust 十二笔原 TC 事务、原 Java Undo parser、原生列索引/时间读取、RR、预算拒绝及 MDL 取消均通过；各 850 passed / 418 ignored，严格 Clippy 通过。默认适配仍无 ORM 驱动，核心无 ORM 依赖。原生 ConnectionTrait/基本模型返回不再是完全缺失项，关系/聚合/更多表达式/流式/嵌套事务/迁移/2.x、完整 SQL 和生产范围仍开放。

[原生单表计数/分页与只读 LIKE](../phase-2/evidence/seaorm-pagination/README.md)已补齐独立 COUNT(*) 计划和共用事务边界，不用普通读取 1025 行探测上限截断统计。双版本实际验证 3006 行原生 Paginator、分页流、LIKE/ESCAPE/NULL、RR/未提交可见性及十二笔原 TC 实体提交/补偿；各 853 passed / 419 ignored、严格 Clippy 通过。该受限分页矩阵不再是完全缺失项，通用聚合/关联、写入 LIKE、游标协议、嵌套事务和完整 ORM/更多适配器及后续阶段仍开放；rbatis 尚未接入，未作排除决定。

[rbatis 接入前兼容基线](../phase-2/evidence/rbatis-compatibility/README.md)现已用发布包维护补丁验证当前 rbatis 4.9.11 的双 Rust 1.85/1.99 编译、八项实际 CRUD/动态宏分派及精确值测试，严格 Clippy 通过，恢复原宏驱动复现三项池查询失败。该探针独立于正式工作区，原十三个正式 crate 和根 lock 未改变；不能计为 rbatis adapter 已实现。正常依赖图还确认 time 0.3.45 的现有告警被 fastdate 激活，因此先继续处理生产接入所需依赖安全和正式原事务执行器、真实 TC 验收。完整计划范围与剩余门禁保持不变。

[time RFC 2822 源码安全回移](../phase-2/evidence/time-rfc2822/README.md)已保留 Rust 1.85，并用六个原版独立进程栈溢出、双版本十二个同输入/同栈大小正常错误及官方递归函数对照验证修复。正式根与 rbatis 探针锁定 `0.3.45+seata.1`；双版本工作区各 853 passed / 419 ignored，功能与 rbatis 各八项及严格 Clippy 通过。未修改上游锁文件仍报告原 time 漏洞；维护 path 包在工具中未再报告该项，故不以退出码 0 冒充源码证明。SQLite 原发现和 rbatis 的 lru unsound 警告、下游补丁发布集成及生产安全门禁继续开放。下一步推进实际 rbatis 原事务执行器，同时处理其真实依赖安全缺口；完整 Phase 0–7 仍未完成。

[正式 rbatis 原事务适配](../phase-2/evidence/rbatis-mysql/README.md)现已新增独立工作区 crate，真实 Executor 持有并交还原事务，原生 CRUD、COUNT、精确原值与回执通过双 Rust 十二笔原 TC 提交/补偿及原 Java parser/锁/SHA/回调核验。负 TIME/UTC、快照、配置/预算拒绝、取消毒化和 Drop 回滚/MDL 释放实际通过；各 861 passed / 420 ignored，四包严格 Clippy 及九项独立兼容/缓存检查通过。lru 0.18.2 已移除两项旧 unsound 警告，SQLite 原发现和维护补丁发布仍开放。rbatis 不再是完全未接入项；完整插件/分页/类型生态及全部 SQL、写入器、生产范围与后续阶段继续交付，不据此关闭完整 Phase 0–7。

[统一客户端入口](../phase-2/evidence/client-mysql/README.md)已落实原架构 §5.3：相同配置/身份/传输策略驱动显式 TM/RM 角色，部分启动失败清理和两方独立关闭错误；实际 TCP/mTLS、持有日志租约、取消/Drop 后 Pending 保留通过。双版本原 Java TC/MySQL 十二笔 rbatis 提交/补偿、原 Java parser/SHA/锁/回调以及各 870 passed / 421 ignored、严格 Clippy 和独立源码反例验证通过。统一入口不再完全缺失，但恢复控制权限仍须按原持久来源契约显式配置，WP05 全部 SQL/写入器、WP07 生产部署/运维/长时负载和后续 Phase 5–7 未关闭。

[写入 LIKE 与当前完整 SQL 矩阵](../phase-2/evidence/write-like-full-matrix/README.md)现已在共用有界谓词中实现 UPDATE/DELETE 的 LIKE/NOT LIKE。保留 28 项原用例并新增 20 项，双版本双方向共 192 笔原 Java TC 事务，原 Java Druid/JDBC/Undo parser、影响行数、锁、原子 SHA 及补偿全部通过，另验证每组 7 项零匹配不形成内存 Undo。双版本各 873 passed / 421 ignored、五包严格 Clippy 通过；实施前的实际双版本 RED 保留。Java 默认转义与当前 NO_BACKSLASH_ESCAPES 模式的差异已记录，完整多模式支持、完整 SQL、所有写入器与生产门禁、后续 Phase 5–7 仍未完成，不据此关闭 WP05 总 Gate。

[配置与登记就绪](../phase-2/evidence/client-configuration/README.md)已在正式 client 中实现可选严格 JSON schema、非秘密配置与运行时资产分离、三角色匹配、TM/RM 原生登记等待及只读采样。真实资源修订/期限/关闭/取消、Pending 日志重开、TCP/mTLS 通过；两个版本十二笔原 TC 事务及各 887 passed / 422 ignored、严格功能矩阵与隔离未知字段反例通过。默认库图不含 JSON，配置库图不含数据库/ORM。仅完成配置/就绪增量，配置热加载、发现/集群、HTTP 业务健康路由、实际部署/证书运维与长时负载、全部 SQL/写入器和生产总门禁及 Phase 5–7 继续开放。


[认证 HTTP 探针](../phase-2/evidence/client-health/README.md)已实现可选 `/livez`、`/readyz` 和共享单向排空标志，复用回环认证及请求预算；真实登记、资源修订和拥有者关闭均驱动实际 HTTP 状态。两版本各 891 passed / 422 ignored、默认及严格 Clippy 通过，移除登记检查的隔离反例两版均实际失败。此项只证明进程端点存活/网络登记就绪；数据库健康、RM host 进程接管与 Undo 改写/恢复联试按新增宿主契约继续实施，全部生产门禁和后续阶段仍开放。


[MySQL RM host 首期运行入口](../phase-2/evidence/mysql-rm-host/README.md)已成为可执行工作区示例，正常构建不启用 changed-COMMIT。静态双文档/环境引用/TLS 校验、有界部署绑定检查、原 TC RM 登记、认证探针、独立清理及日志重开在两个版本十八个真实进程场景通过；各 895 passed / 422 ignored、严格 Clippy 与 Windows release 检查通过。当前运行包没有 Pending 分支，不能据此关闭宿主恢复契约；接下来完成原 TC 下持久 Pending 接管、杀死后恢复、Undo 改写拒绝和恢复原字节继续完成，完整生产门禁及后续阶段仍开放。


[宿主 Pending 恢复现场](../phase-2/evidence/mysql-rm-host-recovery/README.md)补齐双版本双方向四笔真实原 TC 事务：rbatis 原事务提交业务/Undo/摘要，第一宿主持久 Pending 后死亡，第二宿主 recover 拒绝仅空格改写的 Undo；恢复原字节且 PID 不变后原分支完成。独立数据库、日志重开、原 Java parser、固定 Java 状态枚举和透明逐连接帧核验通过；各 895 passed / 423 ignored、client/host 严格 Clippy 通过。首期宿主恢复项不再列为缺失，宿主 mTLS、证书运维、权限/负载/Linux、完整 SQL/写入器、生产门禁及 Phase 5–7 仍开放。


[宿主 mTLS 材料与握手](../phase-2/evidence/mysql-rm-host-tls/README.md)取得双版本三十六个真实进程场景证据。正确身份先完成 TLS 1.3 双向握手再转发原 TC 登记，错误 SAN/根/客户端在实际握手阶段拒绝且无原生字节/TC 连接，六类材料错误静态拒绝；私钥仅在 D 盘。各 895 passed / 423 ignored、严格宿主/MySQL Clippy 与 Windows release 检查通过。采用显式回环终结器部署模型；数据库 TLS、TLS 下恢复组合、证书更新/吊销、生产代理、权限/负载/Linux 以及完整阶段仍开放。


[mTLS 下客户端换证恢复](../phase-2/evidence/mysql-rm-host-renewal/README.md)已取得双版本双方向四笔原 TC 事务。旧/新证书签于同一 CA，TC 信任摘要不变；真实 TLS 会话以后端端口映射到原生连接，证实首宿主用旧身份、接管者用新身份。持久 Pending、Undo 改写拒绝/原字节恢复、同 PID 同分支完成、原 Java parser 和原 TC 帧通过；各 895 passed / 424 ignored、client/host/TLS 夹具及明文生产者严格 Clippy 通过。该项是重启换证交接，证书到期/吊销、根迁移、热加载、数据库 TLS 与完整生产和后续阶段仍开放。


[MySQL 有界标量函数](../phase-2/evidence/mysql-scalar-functions/README.md)已在正式表达式验证器支持 ABS/IFNULL/COALESCE 的 SET/WHERE 列上下文，保持纯函数白名单、参数/深度预算与原镜像/事务/锁/Undo 门槛。双 Rust 新增 64 笔真实原 TC 事务与原 Java Druid/JDBC/Undo 对照，原矩阵另回归 192 笔通过；各 899 passed / 424 ignored、五包严格 Clippy、缺失功能 RED 与隔离移除准入反例通过。仅三函数有界增量，不计完整 SQL、全部写入器、生产总门禁或后续阶段完成。


[有界 CASE](../phase-2/evidence/mysql-case-expressions/README.md)已实现 SET/WHERE 简单与搜索 CASE、1–16 分支、隐式 NULL、嵌套及既有函数/LIKE 条件。双版本 64 笔原 TC 事务证明绑定顺序、原 WHERE 失效后的主键镜像定位、原 Undo/SHA、锁和补偿；原 Java Druid/JDBC/Undo 对照通过。各 904 passed / 424 ignored、五包严格 Clippy 和最终源码的隔离准入移除反例通过；不关闭完整 SQL/全部写入器、生产门禁及后续阶段。


[数据库 TLS 组合恢复](../phase-2/evidence/mysql-rm-host-database-tls/README.md)已取得双版本四笔原 TC 事务、十项数据库身份拒绝和实际会话 TLS 1.3 证据。正常宿主以 X509 账号接管 Pending，拒绝 Undo 改写并在原字节恢复后保持同进程/分支完成；原 Java JDBC 验证数据库身份，原 parser/帧/锁/摘要/终态通过。各 904 passed / 425 ignored、严格 Clippy 通过。首轮观测误判保留并修正，不改产品连接池；生产账号最小权限、证书生命周期、Linux/长负载、完整 SQL/写入器与 Phase 5–7 继续。


[有期限数据库就绪](../phase-2/evidence/mysql-rm-host-health/README.md)已将正常宿主的网络登记探针扩充为显式数据库绑定健康组合。实施前真实 RED 留存；双版本 20 个宿主场景验证绑定错误/撤权/数据库停止及恢复时同进程 503/200，live/认证不变，原 TC 登记不重复、零业务事务。当前源码另重跑四笔 X509/TLS Undo 接管；各 911 passed / 425 ignored、严格检查与双版本隔离移除门禁反例通过。默认库探针语义兼容、正常宿主业务 COMMIT 门禁不变。完整业务表权限、生产最小权限/长期负载/Linux、完整 SQL/写入器及 Phase 5–7 继续。


[批量自增](../phase-2/evidence/mysql-auto-increment/batch_readme.md)现由同一 RR 视图与原回执首 ID 读取实际键，不用连续/步长推算，支持生成与混合显式/生成的 2–1024 行。原 13 项保留并扩充到 26 接受/1 元数据拒绝，双版本 104 笔原 TC 事务、八个外部插入屏障、四个独立快照场景及原 Java Undo/SHA/锁/帧/补偿通过。各 912 passed / 426 ignored、四包严格检查、真实 MySQL 当前读隔离反例通过。生成键批量不再列为完全未实施；全部 ORM API、整数/JDBC 配置、完整 SQL/写入器及生产和 Phase 5–7 继续。
