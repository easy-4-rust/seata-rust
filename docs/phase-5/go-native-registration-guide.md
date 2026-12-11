# 原 Go TM 异步注册与 Rust TC

本增量依据[验收契约](go-native-registration-contract.md)，支持固定原 Go SDK 的异步 TM/RM 注册信封。业务侧 rbatis 适配不变；TC 内部会话存储继续使用现有 SQLx 实现，本次不包含 ORM 迁移或选型比较。

## 原因与执行路径

原 Go Getty `OnOpen` 使用 `SendAsyncRequest(RegisterTMRequest)`，实际线缆信封为 `RequestOneway`，但原 SDK 仍等待注册响应。TC 先前只接受同步普通注册，因此连接被关闭，未产生全局事务。传输回复和请求准入现仅对两个注册消息对开放例外；沿用原身份、角色、资源、编号历史及预算校验。普通事务 oneway 继续拒绝，Java 合并信封例外保持原有范围。

```mermaid
sequenceDiagram
    participant G as 原 Go Getty / TM
    participant B as 显式回环到 mTLS 桥接
    participant T as Rust TC
    participant C as 独立验收控制器
    participant M as MySQL 会话库
    G->>B: 原异步注册信封及请求编号
    B->>T: 原字节透传
    T-->>B: 同编号、同响应族 identified=true
    B-->>G: 原字节透传
    C->>B: 独立观察实际注册响应
    C-->>G: 释放业务调用屏障
    G->>T: 原 SDK Begin / Commit 或 Rollback / Status，经桥接
    T->>M: 会话、版本、SHA-256、回执同事务持久化
    C->>M: 独立读取原 XID、终态及回执
```

Go 原始提交为 `82570d905919c1c66bb025a3a5979f25390de498`。归档中 845 个原始文件（含 714 个 Go 源码及模块文件）逐字节保持不变；只添加自有调用入口。`go.mod`、`go.sum` 不改，兼容候选 0001–0006 未应用。原模块是 v2，但原协议版本常量为 `1.1.0`，核验器从固定归档读取该值。

## 验证方式

运行器 `tools/formal-source-junit/go_rust_tc_tm.py 1.99` 和 `1.85` 分别拥有独占 TC、MySQL、标准 Java TLS 桥接和 Go SDK 进程。每组执行两个不同 XID、六个原 TM 调用，核对提交/回滚终态 9/11、各三版会话、共六条操作回执及零分支/行锁。心跳编号使用独立方向/消息域，不与注册编号混淆。

`go_tm_wire_verify.py` 独立解码双向帧并核对物理 SQL；`go_tm_verifier_controls.py` 只修改离线证据副本，验证错误注册响应编号、错误响应族、物理摘要损坏以及同步改写状态/载荷/有效摘要都会被拒绝。这是核验器反例，不代表线上故障注入或额外保护能力。

共享宿主夹具同时修复了 Windows 时钟重复造成的并行目录碰撞：目录加进程内原子序号，遇到已存在目录只尝试另一个自有目录。固定时间值、八线程并发测试保留修复前失败和修复后结果，清理仍受规范化父目录约束。

## 兼容性边界

桥接只透传原帧，是显式传输配置，不是原 Go/Java SDK 自带 TLS，也不是 Java V4 签名。独立观察注册完成后的业务屏障和宿主的重试/传输配置均有记录，不能据此声称所有默认初始化/重连行为通过。

Go 本组仅验证 TM；没有执行 Go RM 业务 SQL、分支 Undo 或实际反向更新。共享 TM/RM 连接、资源重登记、多资源/多端点、重连及更多失败路径仍需实现和验收。现有连接身份不可换绑，不能为通过联试放宽该约束。完整 Java/Go SDK、Phase 5、Phase 6–7 和全计划仍未完成。

## 最终现场（2026-12-11）

[独立审计](evidence/gnu-tc-async-registration-20261211_101731_0d0318ab/audit.json)核验执行源码、原上游字节、编译器/二进制、原帧、物理 SQL、进程和容器清理。GNU/Windows 矩阵输入分别为 600/362 个；SDK 输入分别为 Java TM 319、Java RM 322、Go TM 323 个。

| Rust | SDK 配置 | 最终现场 |
|---|---|---|
| 1.99 | java-tm-false | [证据](evidence/java250-rust-tm-20261211_101822_1332c5a7/profile.json) |
| 1.99 | java-tm-true | [证据](evidence/java250-rust-tm-20261211_101850_6422ae6a/profile.json) |
| 1.99 | java-rm | [证据](evidence/java250-rust-rm-20261211_101918_11d93f89/profile.json) |
| 1.99 | go | [证据](evidence/go-rust-tm-20261211_102026_dec6e415/profile.json) |
| 1.85 | java-tm-false | [证据](evidence/java250-rust-tm-20261211_101855_09a04b40/profile.json) |
| 1.85 | java-tm-true | [证据](evidence/java250-rust-tm-20261211_101923_6dc01c6d/profile.json) |
| 1.85 | java-rm | [证据](evidence/java250-rust-rm-20261211_101950_2f24c550/profile.json) |
| 1.85 | go | [证据](evidence/go-rust-tm-20261211_102054_e43eeeb8/profile.json) |

Windows 26 项、GNU 28 项真实 MySQL 用例通过；GNU 每版 20 个默认测试可执行文件共 17 passed / 14 ignored，ignored 数据库用例另行实际执行。四次 PID 1 信号、两次实际 TC SIGKILL 恢复及八组 SDK 回归通过，最终 82 个 owner 容器全部清理。双版本完整工作区默认各 970 passed / 292 ignored，TLS 各 979 passed / 295 ignored；服务端/传输包双配置严格 Clippy 与格式检查通过。默认工作区结果来自夹具修复前同增量运行，该夹具只在 TLS 测试中启用；TLS 和所有最终矩阵/SDK 均在修复后重新执行。既有其他包格式差异未在本轮修复，不能宣称全工作区格式全绿。

原 Go 基线失败保存在 [20261201 原注册现场](evidence/go-rust-tm-20261201_191842_d6515256/profile.json)：原异步注册未获响应、SDK 非零退出、全局记录为零。独立审计同时保存两个目标单元行为失败、原夹具并行失败和固定时间失败。早先 20261211_09 开头的成功运行保留其原源码快照，不能替代本节最终源码证据；`mysql-tc-async-registration-20261211_094835_0f54adc0` 是运行器输入文件名修正前的 setup failure，不计为产品行为红灯。
