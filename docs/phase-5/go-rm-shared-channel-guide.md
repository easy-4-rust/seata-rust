# 原 Go RM 共享通道失败基线

后续显式共享授权实现见[共享身份说明](tc-shared-identity-guide.md)。本页保留独立稳定身份换绑被拒绝的历史基线及其证据。

[调查与验收契约](go-rm-shared-channel-contract.md)和[独立审计](evidence/go-rust-rm-registration-20261211_102836_f273c533/audit.json)已在 Rust 1.99/1.85 上复现同一行为。生产基线为 `0be4ec02043598bd178d1979ce69ec4cc0f57698`；生产代码、Cargo 和既有持久格式均未改。

## 实际观察

```mermaid
sequenceDiagram
    participant G as 原 Go Getty / AT 驱动
    participant B as 显式 mTLS 透传桥接
    participant T as Rust TC
    participant M as MySQL
    G->>B: 原异步 TM 登记（协议版本 1.1.0）
    B->>T: 同一通道、原字节
    T-->>G: 同编号 TM identified=true，经桥接
    Note over G: 独立观察实际响应后释放初始化屏障
    G->>M: 原驱动连接并 SELECT VERSION()
    G->>B: sql.Open 原 AT 驱动生成同步 RM 登记（版本 1.5.2）
    B->>T: 同一通道、精确原资源
    T-->>G: 同编号 RM identified=false，经桥接
    Note over G: 原 RegisterResource 记录失败日志后仍返回 nil
    Note over G: sql.Open 返回非空 DB、nil error
    Note over G: 自有宿主等待独立观察，明确拒绝后非零退出
```

两份旧式 TM/RM 凭据均合法，绑定同一客户端叶证书和相同应用/组，但各自拥有独立稳定实例。原 RM 资源与配置逐字节相同。当前单角色连接按已有不可换绑约束拒绝第二份身份。原 `pkg/rm/remoting/getty/rm_remoting.go#RegisterResource` 在失败分支调用 `onRegisterRMFailure` 后返回 nil；这是固定上游的实际行为，未打补丁。

每版实际捕获四帧：一个异步 TM 请求/成功响应、一个同步 RM 请求/拒绝响应，均在连接 1。原 AT `sql.Open` 实际执行原 `OpenConnector`、`DBResource`、`ATSourceManager` 和 RM 网络调用。MySQL 查询日志包含原 `SELECT VERSION()`，尚未执行业务事务或二阶段回调。

## 证据与边界

| Rust | 最终现场 | 结果 |
|---|---|---|
| 1.99 | [原帧与 SQL](evidence/go-rust-rm-registration-20261211_102836_f273c533/wire-sql-verification.json) | TM true、RM false、sql.Open nil |
| 1.85 | [原帧与 SQL](evidence/go-rust-rm-registration-20261211_102928_fd576004/wire-sql-verification.json) | TM true、RM false、sql.Open nil |

每版 323 个执行输入与当前源码一致。固定归档 845 个原文件、714 个 Go 源码/模块文件逐字节保持不变，只添加自有调用入口；go.mod/go.sum、原 SDK 注册/编码/响应处理函数不改，兼容候选未应用。原 Go 1.25.3 编译器、模块校验和、Rust 编译器及 TC 二进制摘要均核验。

独立 SQL 各确认零全局、分支、行锁、锁声明及操作回执，业务值保持 100。两个 SDK 宿主按观察到的明确拒绝非零退出，两个桥接/TC 正常退出，两个独占数据库容器已清理。这是未实现的互操作基线，运行器 PASS 表示成功复现拒绝，不能算 Go RM 成功。

核验器仅对 D 盘离线证据副本做四项反例：改 RM identified=true、改响应编号、改业务值、把 RM 请求/响应搬到不同连接，双版均拒绝。反例不修改线上服务或原 SDK，不能计为线上容错验证。

本次只新增验收宿主、运行器、核验器与文档。既有工作区生产测试沿用 `0be4ec020` 的实际通过记录，未重复运行全工作区，也未声称已经实现共享授权或业务 AT 提交/补偿。

## 下一步实施约束

计划为同一个稳定实例增加显式的 TM/RM 联合授权，原连接身份及完整授权资源在首次注册后保持不变。旧单角色配置、错误凭据/证书、身份改绑和越权拒绝保持；不会把现有两份独立凭据自动合并。

TM 与 RM 注册分别激活对应请求能力；原 RM 资源逐项显式登记后才发布目录路由。重复注册、后续资源登记和同代际清理须保持已有路由，重连重新登记，不能由 TM 注册发布尚未登记的 RM 资源。实现后再运行原 Go 真实 MySQL AT 提交/回滚、双工具链和既有 Rust/Java/Go TM 回归，不能用本失败基线代替业务验收。

Go RM、完整 SDK、Phase 5、Phase 6–7 与全计划仍未完成。
