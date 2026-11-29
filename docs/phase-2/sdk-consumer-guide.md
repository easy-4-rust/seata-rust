# 独立应用使用当前 SDK

当前 SDK 需要应用根显式选择六项维护补丁。Cargo 的根 patch 规则见[官方参考](https://doc.rust-lang.org/cargo/reference/overriding-dependencies.html#the-patch-section)：依赖库自身的根配置不会替应用配置这些补丁。直接引用子 crate 的消费者已实际解析出 registry 版 sqlx-mysql 和 rsa 0.9.10；因此不能把仓库内构建成功等同于外部应用已经取得认证修复。

SDK 现有[维护驱动构建门禁](mysql-driver-profile-guide.md)：漏配 MySQL patch 或版本标识不兼容会在构建期拒绝，不能静默继续。应整体更新配套 SDK/驱动，而不是只在旧 fork 增加一个常量；源码、依赖与认证行为仍需实际核验。

`tools/export_sdk.py` 提供当前受测的显式集成路径。它不安装工具、不联网、不执行构建或发布，不改变 SDK 源码。要求 Python 3.12+；构建端需要已有 Rust 工具链、原生编译器及普通 Cargo 依赖缓存。本期实际验证平台为 Windows x86_64，Rust 1.99.0/1.85.0；其他平台仍单独验收。

```powershell
python -B tools/export_sdk.py --output D:/deliveries/seata-sdk
python -B tools/export_sdk.py --verify D:/deliveries/seata-sdk
```

输出目录必须尚不存在，且位于源仓库之外。导出器检查 SDK 范围的 Git 状态，拒绝已跟踪修改和未跟踪源码；先按项目流程提交 SDK 源码，再导出。文档、历史证据及不属于 SDK 的工具修改不会被夹带。输出包含：

| 路径 | 内容 |
|---|---|
| `sdk/` | 原 workspace 成员与六项补丁的已跟踪原字节、迁移、许可证及补丁来源文件 |
| `app/` | 独立 Cargo workspace，显式根 patch、相对 SDK 路径、消费者示例和锁文件种子 |
| `bundle.json` | Git 来源、源码树 SHA、导出器/模板 SHA 与逐文件摘要 |
| `verify_bundle.py` | 无需原仓库即可运行的离线目录核验器 |
| `sdk-bundle.zip` | 固定时间戳与文件模式的可复现压缩包 |

先核验原始交付包，再解压或复制到一个新的开发目录。核验也支持没有外层 ZIP 的解压目录，直接运行 `python -B verify_bundle.py --verify .`。保留 sdk/app 的相对位置；不要只移动一个子 crate。原包保持只读，在副本的 app 目录初次为应用生成锁：

```powershell
cargo +1.85.0 check --offline --all-features
cargo +1.85.0 run --offline --locked --bin seata-sdk-consumer
```

初始 `app/Cargo.lock` 是 SDK 的版本种子，不是已初始化的消费者锁；首次命令会为新应用整理它。审阅并保存生成的锁，之后都用 `--locked`。本期实际比对所有既有依赖的名称/来源/版本组合，默认及扩展配置均未漂移。初始化锁或产生本地构建产物后，工作副本自然不再匹配原包的文件摘要。

默认 feature 为空。有变化 COMMIT 仍须显式启用 `experimental_changed_commit`，它不会因导出而成为生产能力。其他转发 feature 包括 `borrowed_connection`、`config`、`tls`、`xa`、`tcc` 和 `application_signals`。默认示例真实运行任务作用域和 HTTP 传播原语，编译约束保证原 rbatis Executor 与 SeaORM ConnectionTrait 使用同一依赖实例；它不会发起全局事务或写业务数据。

只有显式设置 `SEATA_CONSUMER_MYSQL_PORT/USER/PASSWORD/DATABASE` 才启用示例的私有回环连接探针。它明确使用仅限字面回环的测试 TLS 关闭选项，核对 SDK 实际 MySQL 会话并关闭连接；不代表生产 TLS、Undo、全局提交或完整数据库验收。

[实际验证](evidence/sdk-consumer/README.md)覆盖两套 workspace 真正分离、导出后搬迁、六项实际补丁来源、依赖图无 rsa、双版本默认/扩展构建运行、默认 COMMIT 编译拒绝、显式启用后可编译，以及四次真实 MySQL 冷认证和错误密码拒绝。SDK 原有事务实现、Java Undo 格式与默认安全门禁均未更改。

这不是完整 crates.io 发布或全量 registry vendor 包，也不替代原仓库的全部历史/原语言测试环境。现有普通 path/git 子依赖不会自动修复；应用根必须保留生成的六项 patch，或者另行交付并验证发布 fork/上游集成。完整依赖安全审计、Linux、全部写入器、生产部署及 Phase 5–7 继续原门禁。
