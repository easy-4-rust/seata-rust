# Linux XA 数据库故障：显式 TC 测试补丁剖面

对应[故障契约](../../linux-xa-database-faults-contract.md)、[机器状态](../../linux-xa-database-retry-guard.json)及[可审查补丁](../../../../compatibility/seata-java/tc-retry-guard/README.md)。这里的有效 TC 是“固定原 JAR＋显式 SessionHolder 测试 overlay”，不能称为未修改原 TC 通过。

## 结果

本剖面使用 15 秒 TM 请求预算。

| 证据 | 实际范围 |
|---|---|
| `20261130_170647_6253b53f` | 双 Rust 1.99/1.85 GNU ELF；正常、优雅重启、SIGKILL 各双方向，共十二笔全局事务，其中八笔数据库故障。完整 SQL/帧/环境验证通过。 |
| 原进程与数据 | 八次停止均在原 Prepare 后、唯一 End 前；四次优雅退出 0、四次 KILL 退出 137。保留 MySQL 容器/数据目录/UUID，进程确实重建；TC、Rust 客户端和稳定网络容器保持原 PID/启动时间。 |
| 原分支终态 | 故障前后完整 Prepared、不可见业务、原 TC 全局/分支及 014–018 精确身份/版本/实例绑定一致。释放屏障后，原 TC 原回调完成同一分支；原生 START/END/PREPARE/结束各一次，单次 Begin/登记/End，无业务重放。 |
| 类型与终态 | 十二次实际初始返回均为 Observed；指标 observed=1、active=0、其他结算及相反方向为零。最终方向另外由原 TC 日志、回调、业务、协议表、Prepared 清理和 CRC 日志核对。 |
| `audit/overlay-build` | 完整原 SessionHolder 字节码实际失败于目标断言；补丁字节码通过六项锁/回调/重新调度测试。只输出主类、NoArgsFunc 和 javac 生成的枚举 switch 伴随类三项。 |
| `audit/*controls.json` | 公共 XA 十四项、数据库故障十六项、类型追踪十三项、overlay 八项，共五十一项重算 catalog 后的语义削弱全部拒绝，原包前后基线通过。 |
| Python 测试 | 四项停止目标保护及四项因果解析通过。保护测试使用 RuntimeError 哨兵，避免被 assertRaises(AssertionError) 吞掉自身失败；四项禁止命令分发的对照实际报错，不执行外部命令。 |
| `audit/actual-cleanup.json` | 原失败、初次补丁、正式补丁及保留数据诊断四个自有上下文再次查询，均无容器残留；原数据库、日志、二进制与反例保留 D/E。 |

停止目标在执行前核对 owner、原容器 ID、固定镜像、独占 D/E 数据挂载和网络容器。透明代理没有注入、翻译或合成响应；两次线缆事件前缀证明重启检查完成前尚未发送 End。TC 与资源共用的真实数据库一起中断。

## 补丁来源与限制

[无补丁失败现场](../xa-linux-database-faults/README.md)确认固定 TC 调度器在数据库异常后不再重排；原失败结论保持。补丁仅独立记录“取锁”与“回调成功执行”，保留原 finally 的锁释放。成功回调后即使释放异常仍返回 true，防止因此盲重放已完成动作。调用方收到 false 后沿用原调度器继续扫描，不新增任何事务决定。

运行器默认不启用 overlay。只有明确传入 `--tc-retry-guard MANIFEST` 才只读挂载它；固定原 JAR 和驱动继续核验原摘要。验证器核对固定源、补丁、编译清单、三项 class、实际挂载及 `tc-retry-class-load.log` 中 SessionHolder 的真实加载来源。不能仅凭文件存在或 JVM 参数存在宣称补丁生效。

`20261130_170157_b75be541` 已执行十二笔并通过物理/帧检查，但最初环境验证器只允许两项 class，遗漏合法的 javac switch 伴随类而拒绝。诊断包及拒绝日志保留，不纳入正式通过数量；修正明确白名单后完整重跑，正式包没有跳过来源或环境检查。

本轮未修改 Rust、依赖、迁移或公开默认，未重跑完整 Rust 工作区或 Clippy。其他版本 TC、其他 TC 调度器/存储、RM/TC 进程崩溃、原生控制写后故障、TLS/权限、生产部署、无补丁原 TC 门禁、完整 Phase 4/WP05/WP07 和 Phase 5–7 继续开放。没有发布或部署修改版 TC。

## 重放

先在新的 D/E 独占目录构建补丁并执行实际原版失败/补丁通过的六项类测试；再显式选择该剖面。不能向原 Jar 写入 class。

```powershell
python -B tools/formal-source-junit/tc_retry_guard_overlay.py E:/codex-builds/tc-retry-guard-new
python -B tools/formal-source-junit/linux_xa_original_tc.py --database-faults --typed-end-trace --tc-retry-guard E:/codex-builds/tc-retry-guard-new/manifest.json --build-199 ABSOLUTE_199_JSON --build-185 ABSOLUTE_185_JSON --work-root D:/codex-builds
python -B tools/formal-source-junit/validate_linux_xa_environment.py docs/phase-4/evidence/xa-linux-database-retry-guard/20261130_170647_6253b53f
python -B -m unittest discover -s tools/formal-source-junit -p test_xa_database_fault_guard.py -v
```

对新输出目录重新验证。历史固定包要求当前执行输入与封存源码相同；不能通过改写旧来源记录消除差异。后置审计工具单独封存，不冒充预先存在的运行输入。
