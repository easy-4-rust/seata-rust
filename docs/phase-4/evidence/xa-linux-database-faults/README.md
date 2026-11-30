# 无补丁原 TC：数据库故障门禁未通过

对应[契约](../../linux-xa-database-faults-contract.md)。`20261130_164506_6641f9a1` 使用固定原 JAR，没有 retry overlay；本目录保留实际失败，不声明十二笔矩阵通过。

## 已证明的失败

Rust 1.85 的 `restart-rollback` 场景收到原 TC 的 Success/Rollbacked 和原分支回滚成功响应，TC 也记录全局成功。但 Rust 在原有 25 秒截止内仍读到该 XID 的持久 TC 记录，测试实际退出 101。该场景不能计为通过；不能仅靠成功响应或日志关闭故障门禁。

清理原服务后，用独占诊断 MySQL 打开同一保留数据目录，只读核对逻辑状态，再停止并移除诊断容器。原 server_uuid 相同：全局行仍为 Rollbacking=4，分支表、AT 锁、业务行和 Prepared 已空，014 原身份为 Rollback/Completed。没有手工删行、补写终态或重发全局 End。此检查排除了只在旧观察连接上读到陈旧快照的解释。

日志实际记录数据库关闭时的 `DataAccessException: Server shutdown in progress`，调用链经过 `handleRollbackingByScheduled` 和 `distributedLockAndExecute`。固定源显示：已取锁后的回调异常被捕获，函数仍返回 lock=true；外层只在 false 时重排，而异常路径尚未执行扫描尾部的重排。调度停止发生在共享 TC 的更早故障窗口，不能据场景标签把它归因于 Rust 1.85。

`validate_tc_retry_guard_failure.py` 核对原包摘要、封存源码、固定 Java 源/版本、无 overlay 的启动参数、单次原 End、成功回复、原分支、实际类型记录、保留数据库 UUID/原身份及错误调用链，输出 `ORIGINAL_TC_SCHEDULER_FAILURE_VERIFIED`，同时保持 `unmodified_TC_gate_passed=false`。

```powershell
python -B tools/formal-source-junit/validate_tc_retry_guard_failure.py docs/phase-4/evidence/xa-linux-database-faults/20261130_164506_6641f9a1
```

## 后续补证

[显式测试补丁剖面](../xa-linux-database-retry-guard/README.md)另行验证调度返回值修复和十二笔真实故障事务。它不改变本目录的失败结论，不修改 oracle 或固定原 JAR，不自动启用生产补丁。原始数据库、二进制与日志保留于 E 盘；实际清理复核见补丁剖面 audit。无补丁共享数据库故障门禁、完整 XA 与生产部署继续开放。
