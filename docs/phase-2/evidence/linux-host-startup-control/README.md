# 正常宿主一次性启动控制与真实资源清理

对应 [启动控制契约](../../../phase-1/mysql-rm-host-startup-control-contract.md)，延续 WP07。保留 MySqlRmHost::start 原签名，增加 start_controlled 与 HostStartupControl；主入口在启动中收到停止/日志失败时，等待同一个初始化 Future 并合并实际清理标志。

```mermaid
stateDiagram-v2
    [*] --> Fresh
    Fresh --> Starting: 独占领取
    Fresh --> Closed: 停止请求
    Starting --> Closed: 停止请求
    Starting --> Finished: 原初始化返回
    note right of Closed
        关闭位只表示停止接纳
        等待原 Future 及资源清理
        原 Future 返回值才是结果
    end note
    note right of Finished
        成功或失败均消耗控制器
        不再控制已返回的运行宿主
    end note
```

控制器用原子状态线性化关闭和完成，拒绝重复/并发复用。每个已完成的资源获取步骤后检查关闭请求，关闭后跳过后续步骤；当前 I/O 沿用原预算，不取消后重建。cancel_and_wait 在已获得宿主时调用原 shutdown，初始化失败时保留清理事实，返回原停止原因并合并四个独立清理标志。这里只读观察、停止接纳和关闭资源，没有事务重发权限。

## 实际启动用例

最终 [Rust 1.99](20261130_063928_f1ceb2d8/startup-tests/verified.json)、[Rust 1.85](20261130_064028_ab61e5cf/startup-tests/verified.json) 在固定 MySQL/Linux 中各执行四项，共八项：

| 场景 | 实际行为与观察 |
|---|---|
| 预先关闭 | startup_cancelled；无运行账号连接、无登记、无分支日志、无指标监听 |
| 绑定查询锁等待 | 管理员实际 LOCK TABLES；观察运行账号查询处于 lock 等待。取消清理等待 30ms 仍 Pending、同一初始化与连接保留；解锁后返回原 startup_cancelled，跳过后续 TC/日志阶段，连接归零 |
| 登记无应答 | 受控回环 peer 收到实际类型 103 登记但不响应；关闭请求后原预算结束，原 client_start 错误及独立清理标志保持。TCP EOF、数据库连接归零、同路径日志锁重开、指标未绑定 |
| 初始化失败与复用 | 实际连接拒绝得到 database_connect，控制器标记完成；相同控制器再次启动在连接之前返回 startup_control_used |

每项均核对复用拒绝及端口/日志边界。测试随后保持同一 Linux PID 1 和 Tokio runtime 存活，保留两条根观察连接。独立 Docker 管理查询实际得到运行账号连接 **0**、根连接 **3**（包含独立查询），再读取 /proc/1/stat 与 socket fd 后才允许测试退出 0。没有用进程退出或 runtime Drop 冒充连接和文件锁清理。

类型 103 的原帧已由独立解码器复核资源 `jdbc:mysql://127.0.0.1:3306/admission` 与摘要；受控无应答 peer 用于启动生命周期，原 Java TC 的运行回归另行执行。初版测试在旧源码因 HostStartupControl/start_controlled 缺失而编译失败，红色原输出在 audit；这是新接口的编译红色记录。

SQLx 0.8.6 作为宿主测试的直接 dev-dependency，用于管理员独立观测；复用已有锁定版本，仅增加一条锁依赖边。业务回归继续使用正式 rbatis 原事务路径。

## 原 TC 回归与时序修正

普通路径两版各提交/回滚两笔，合计四笔，保留 SIGKILL/Pending、改写 Undo 拒绝、原字节恢复同分支完成、SIGTERM 及原 Java parser。

另完成 [1.99 TLS/日志监督](../linux-host-log-supervision/20261130_064038_ca50e2c7/result.json)和 [1.85 TLS/日志监督](../linux-host-log-supervision/20261130_064524_e87cc48c/result.json)各两笔，合计另四笔。四个容量宿主继续无外部信号自动退出 1；后继宿主续期、受限权限 1142/503、重新授权及同分支收敛通过，日志同步核验保留。正式原 TC 矩阵合计 **八笔**，不把受控 peer 计作原 TC 事务。

Rust 1.85 首轮 20261130_064048_468ac0c5 在重新授权后立即断言 ready，遇到尚未更新的健康采样 503。保留原失败现场；控制器改为保持原 PID、最多 30s 只接受 503/200 的有界等待后，重跑最终现场通过。未改生产健康逻辑，也未忽略其他 HTTP 状态。

## 核验和范围

Windows 双 Rust 宿主各 **10 passed / 2 ignored**，宿主 Windows/GNU 两版全目标严格 Clippy 通过。一个新 ignored 目标已在上述真实 Linux 场景显式执行；没有宣称重新执行全工作区。TLS 现场的旧 transport 检查按来源明确复用一次记录。

[独立核验](audit/checks.json)和各包 audit 检查真实镜像/内核 PID、运行中外部会话计数、实际登记帧、原文件与原 TC 数据。生产/集成输入清单必须完整并对应当前源码；控制器核对该次实际保留的 runner.py 原字节，不把旧现场重标为新控制器执行。部分已通过包沿用修正前控制器，其源码快照仍严格匹配执行摘要。

[八项证据反例](audit/negative-controls.json)先验证副本通过，再重算 catalog 后伪造 runtime 已退出、运行连接未清、根观察连接缺席、登记类型、取消等待状态、日志重开、控制器快照或产品源码清单，全部拒绝。最终目录摘要见 [索引](audit/final-catalogs.json)；核验 JSON 的 catalog_sha256 是加入最终审计文件前的输入摘要。

```powershell
python -B tools/formal-source-junit/validate_linux_host_startup.py docs/phase-2/evidence/linux-host-startup-control/20261130_063928_f1ceb2d8
python -B tools/formal-source-junit/validate_linux_host_startup.py docs/phase-2/evidence/linux-host-startup-control/20261130_064028_ab61e5cf
python -B tools/formal-source-junit/linux_rm_host_recovery.py --startup-control-tests --version 1.85 --build-json <含 startup_control 目标的构建.jsonl> --build-log <构建.log>
```

所有本次容器已清理，开发/缓存/私钥仅 D/E。已交付显式启动控制和上述清理组件证据；主进程 ready 之前真实日志 I/O 故障的原 TC 专项、无限阻塞 I/O、轮转留存、远程采集、长期负载及完整 WP05–07/Phase 5–7 仍开放。当前步骤等待其原有预算，未承诺抢占式中断。
