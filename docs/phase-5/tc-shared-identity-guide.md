# 显式 TM/RM 共享身份

本增量依据[共享通道实施契约](go-rm-shared-channel-contract.md)，在保留旧单角色凭据语义的同时，支持同一稳定实例在同一连接分别登记 TM 和 RM。此前[原 Go 驱动失败基线](go-rm-shared-channel-guide.md)保留了两份独立身份不能换绑的原行为；该行为继续保留。

## 授权与激活

`TcCredential::with_tm_role()` 仅为已有精确资源的 RM 凭据显式追加 TM 授权，返回同一凭据。主角色仍为 `TcRole::Rm`，公开角色枚举和旧构造函数不变；TM 凭据调用该方法返回 Invalid。共享秘密与证书模式均复用原认证方法。

宿主 JSON 在原 RM 项上增加 `"allow_tm": true`。该字段默认 false，必须是布尔值，仅 role=rm 可以启用。仍只配置一个稳定实例、一个认证证明及完整精确资源清单，不自动合并旧两份凭据。

```rust
let credential = TcCredential::for_certificate(
    application_id,
    group,
    client_id,
    TcRole::Rm,
    peer_certificate_sha256,
    resources,
)?
.with_tm_role()?;
```

```mermaid
flowchart TD
    A["配置：同一实例的完整共享授权"] --> B["首次注册<br/>固定应用/组/实例/主角色/附加权限/资源"]
    B --> T["TM 注册成功<br/>激活全局事务能力<br/>不发布 RM 路由"]
    B --> R["RM 资源一注册成功<br/>仅激活资源一<br/>TM 请求仍拒绝"]
    T --> TR["RM 资源一注册成功"]
    R --> RT["TM 注册成功"]
    TR --> C["同一身份同时执行 TM 与已登记 RM 操作"]
    RT --> C
    C --> D["资源二另行登记<br/>保留资源一路由"]
    D --> E["重连重新登记<br/>旧连接退出只清理自身代际"]
```

连接保存的完整身份保持不变。每次请求取得已激活权限的视图：附加 TM 能力须等待实际 TM 注册，分支权限须同时满足完整授权资源和当前连接登记集合。TM 注册不会清空已发布的 RM 路由；新连接不会继承旧连接的已登记资源。

另一份有效凭据、其他应用/组或未授权资源仍被拒绝，并清理该连接自己的路由。新代际已经替换的资源不会被旧连接退出删除。普通事务 oneway、请求历史/预算及原 Java 合并规则均保持。

## 验证范围

新增配置测试先在旧实现实际失败，修复后通过。原生数据库用例覆盖 RM→TM 和 TM→RM 两种顺序、登记前拒绝、登记后两种请求权限、两个资源逐项登记、重复登记、原分支稳定实例、其他有效身份换绑拒绝、新旧连接代际和最终零路由；用例保留一个原全局及分支/锁，以证明连接关闭不会伪造业务完成。

未修改 Go Getty 与原 `seata-at-mysql` 驱动，使用一个显式共享证书凭据，在同一真实连接收到原 TM/RM identified=true。原驱动实际连接 MySQL、读取版本并查询初值 100；独立核对双向帧、原资源、SQL 日志、物理记录及进程清理。初始化屏障与回环到 mTLS 桥接均显式记录，桥接不改写字段。

这里只证明共享注册和原驱动读取。尚未执行 Go RM 的业务 AT 提交/Undo/二阶段补偿；原上游拒绝响应返回 nil 的行为未改，宿主仍由独立响应观察决定是否释放业务操作。不能把读取成功或登记成功计为完整 Go RM。

完整 Java/Go SDK、Go AT 提交/补偿、更多状态/故障、历史升级、Phase 5、Phase 6–7 和全计划继续开放。

## 最终执行现场（2026-12-11）

[独立审计](evidence/gnu-tc-shared-identity-20261211_104305_775ec636/audit.json)逐字节核验源码 ZIP、固定上游、编译器/二进制、原帧、物理 SQL 和清理。矩阵执行输入分别为 602/364 个。

| Rust | 原 Go 共享注册与驱动读取 |
|---|---|
| 1.99 | [原帧与 SQL](evidence/go-rust-rm-shared-20261211_104551_912ce42b/wire-sql-verification.json) |
| 1.85 | [原帧与 SQL](evidence/go-rust-rm-shared-20261211_104601_49c1317e/wire-sql-verification.json) |

原 Go 各 845 文件/714 Go 与模块文件未改，模块依赖构建信息与原 go.sum 相符。原 Java TM 两种合并配置、原 Java MySQL RM 和旧 Go TM 共八组回归通过，另两组为共享 Go 现场。共享核验器在离线副本中拒绝 RM identified=false、错误响应编号、未显式共享授权及改写驱动读值四项反例，不能计为线上故障注入。

Windows 28 / GNU 30 项真实 MySQL 通过；GNU 每版 21 个默认测试可执行文件共 19 passed / 15 ignored，数据库 ignored 用例另行实际执行。四次 PID 1 信号、两次真实 TC 强杀恢复及最终 88 个容器清理通过。双版工作区默认各 971 passed / 293 ignored，TLS 各 981 passed / 296 ignored，服务端/传输目标包双配置严格 Clippy 与 fmt 通过。新用例夹具预算由 8 改为 64 次请求后，真实数据库矩阵和最终 SDK 现场重新执行；默认工作区中的 ignored 用例不计为数据库验收。其他包既有格式差异未在本轮修复，不宣称全工作区 fmt 全绿。

历史 `mysql-tc-shared-identity-20261211_103833_1a27455d`及 `gnu-tc-shared-identity-20261211_104003_b149f503` 保存最初夹具请求预算不足的失败；最早共享 Go 探针保存其当时源码快照，不能替代本节最终来源。正式配置行为红灯及修复前输入保存在最终 GNU 证据目录的 verification 文件中。
