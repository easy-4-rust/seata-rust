# 固定 TC 的调度异常返回值补丁

这是显式选择的测试 overlay，默认不加载，不修改固定 oracle 或原 JAR。补丁适用于仓库当前锁定的 Java 提交；不能当成任意版本 TC 的通用补丁或未经验证的生产安装包。

原 `SessionHolder.distributedLockAndExecute` 在已取锁、回调扫描异常时仍返回 true。`DefaultCoordinator.rollbackingSchedule` 因此不会重排，而失败的扫描也未执行其尾部重排。真实 MySQL 重启已复现该调用链，导致业务已回滚、原全局行仍停在 Rollbacking。

[补丁](session_holder_retry.patch) 独立记录取锁与成功执行；失败返回 false，原 finally 继续释放已取得的锁。成功执行后即使释放异常，也保持 true，避免把已完成回调盲重放。没有变更协议、TC 决定、Rust 错误分类或锁授权。

```mermaid
flowchart TD
    A[已取得分布式锁] --> B[数据库扫描抛出异常]
    B --> C[原版仍返回 true]
    C --> D[外层不再重排]
    D --> E[本现场全局行滞留 Rollbacking]
    B --> F[补丁返回 false 并尝试释放锁]
    F --> G[原调度器重新安排扫描]
    G --> H[同一原分支完成持久清理]
```

`tools/formal-source-junit/tc_retry_guard_overlay.py` 从固定原 JAR 提取编译依赖，用固定源编译完整 SessionHolder；原字节码须实际失败于目标断言，补丁须通过六项真实类测试。测试使用独占配置环境和模拟锁，只证明调度语义，真实数据库联试另行验证。输出 manifest 与主类及两个伴随 class 的 overlay JAR；构建和失败日志保留 D/E。

运行器仅在显式传入 `--database-faults --typed-end-trace --tc-retry-guard MANIFEST_JSON` 时只读挂载并加载 overlay，验证器核对实际类加载来源。无补丁原 TC 的失败、带补丁的结果与生产支持状态分别记录。没有自动部署、发布修改版 TC 或覆盖原验收基线。
