# Phase 5：Go AT 二阶段已执行但响应丢失

规格事实源为原架构计划第 9.2 节的“Undo Log 已清理但响应丢失”和“RM Rollback 请求重复”，延续既有 AT、共享身份和 Linux TC 崩溃恢复契约。生产基线 `589e7e0eca0b2a801a372f3108b56390157a3eeb`，SDK 仅应用已验证的 0007+0008 候选。本增量先验证真实行为；不预设必须修改生产实现。

1. 双 GNU Rust 1.99/1.85、固定 Go SDK、固定 MySQL/Ubuntu 镜像、原 Go AT 驱动及原共享身份。同一 RM 进程、同一数据库、同一 TC 容器，两个原 XID 分别提交/回滚；保留原业务 UPDATE 与 Undo INSERT 同事务事实。
2. 新的独立透明桥接器只扣留 SDK→TC 的首个完整 BranchCommitResponse/BranchRollbackResponse（原生 envelope=1，kind=4/6）。请求必须已实际送达，RM 必须已返回原成功响应。不得扣留请求来冒充响应丢失，不代发/篡改任何原帧。
3. 在响应扣留期间独立读取数据库：业务提交保持 93，回滚已恢复 200，原 log_status=0 Undo 已删除；TC 仍持有原决议、分支、锁及未完成的版本。只有上述事实成立才强杀 owner TC 的 Linux PID 1，确认 SIGKILL/退出 137 且非 OOM，并丢弃旧连接响应。
4. 同一容器/配置/数据库重启，原 SDK 自动重登记，TC 使用同一 XID/分支/资源在新连接重复回调；新原成功响应实际送达。没有重新 Begin、手工 RM 登记或更换分支。
5. 重复 Commit 不产生第二次业务操作；重复 Rollback 不执行第二次补偿。原 Go 在重复回滚且 Undo 缺失时写入 log_status=1 GlobalFinished 防悬挂记录，这是需要保留并验证的原语义。最终 active Undo=0，提交总 Undo=0，回滚恰有一个原分支的 GlobalFinished；TC 分支/锁/claim 清零，终态 9/11，版本及回执连续。
6. SQL 原日志必须证明每分支一次前向业务 UPDATE、回滚一次反向 UPDATE；原 Undo 删除后才发生重复回滚的防悬挂插入，不能人工 DELETE 防悬挂记录来满足零记录断言。防悬挂内容和 context 与固定原 parser/manager 一致。
7. 原 TM 在途 end 请求超时及回滚业务错误文本保持原样；恢复后只通过原 GlobalStatus 查询确认终态，不把普通 Go 错误包装成 Rust 类型化 UnknownOutcome。
8. 独立核对源码/补丁/制品、执行输入、原帧捕获与交付、SDK PID、Docker owner/镜像/同容器三代 ready/退出 137/正常停止、物理持久状态及清理。通过离线篡改证据控制验证校验器会拒绝错误分支、错误方向、旧响应被送达、重复补偿及错误防悬挂内容；这些不是线上故障注入。

本组只覆盖 TC 独立崩溃、RM 已完成二阶段且响应未送达。RM/DB 同时崩溃、数据库 COMMIT 确认丢失、多端点/并发注册表、更多 SQL、gRPC、完整 SDK 与 Phase 5–7 仍需各自证据。原 Go/Java Undo 格式、Rust 生产和依赖保持现状，SHA-256 在 Go 现场仍仅用于独立观察。
