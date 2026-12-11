# Phase 5：原 Go SDK 异步注册与 TM 联试

延续原架构计划 Phase 5、显式证书授权和原生请求契约。固定 Go 提交为 `82570d905919c1c66bb025a3a5979f25390de498`，原始归档 SHA-256 为 `a2876b1118b267ffbf7d73db8e0ef8f18477ae4d2b700944ebcca11871b6db1f`；现有 0001–0006 兼容候选保持独立，不能将候选的结果计入未修改上游。

1. 先用未修改的原 Go Getty SDK 发送真实注册，记录原信封、失败/响应、零事务副作用及清理结果。自有调用宿主和显式回环到 mTLS 桥接可以存在，但不得替换 SDK、改写原字段或预先伪造注册。
2. 仅给 RegisterTMRequest / RegisterRMRequest 的 oneway 信封授予同父编号、同响应族的注册回复能力，identified=false 仍按明确拒绝处理。沿用原证书/秘密、角色、应用、组、资源、实例绑定、编号历史和预算，禁止借此改绑已登记身份或绕过授权。
3. 普通 Begin/Commit/Rollback/Report 等 oneway 继续拒绝；原 Java 平面合并 oneway 例外保持。传输层仍逐项验证响应族、形状和分支身份，不授予任意 oneway 回复权限。
4. 原 Go `tm.WithGlobalTx`、GettyGlobalTransactionManager、原注册/编码/响应处理器和 future 实际完成 Begin、Commit/Rollback、Status。宿主可在原注册响应被独立观察后释放业务调用，以隔离原 SDK 异步初始化的时序；必须显式记录该屏障。
5. 双 Rust 1.99/1.85 分别运行独占 MySQL/TC。固定 Go 源和模块文件逐字节核对，go.mod/go.sum 不变，所有下载、模块/编译缓存及运行输出只写 D/E。独立解码双向原帧并核对物理会话、摘要、回执、XID/终态、进程和 owner 容器清理。受影响的 Rust 传输/授权与 Java 联试需回归。
6. 本组是原 Go TM 的显式传输配置联试；Go RM/真实 SQL、共享 TM/RM 通道、多资源、重连、失败响应及完整兼容仍开放。标准线缆以 Java 为准；不通过为 Go 猜测另一套线缆或把候选默认启用来隐藏差异。
