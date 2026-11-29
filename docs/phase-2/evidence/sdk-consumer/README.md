# SDK 独立消费者交付验收

[契约](../../sdk-consumer-export-contract.md)、[使用说明](../../sdk-consumer-guide.md)、[最终现场](20261130_031627_13fb5aed/result.json)、[可下载源码包](20261130_031627_13fb5aed/sdk-bundle.zip)。SDK 源码基线为 `910c76c53d64d478ec12fabcae12e27a0812eb94`；导出器和示例版本另按实际源文件 SHA 固定。

当前包包含[维护驱动构建门禁](../mysql-driver-profile/README.md)，缺失或错误版本会拒绝编译；普通根 patch 仍需显式配置。025514 是增加该 SDK 门禁前的完整交付，031627 是新源码提交后的重新导出验收。

这是正式导出 CLI 与独立消费者模板，不是继续依赖仓库根 patch 的构建探针。它只读取已提交 SDK 源码并生成全新输出，不覆盖已有目录；完整源字节、迁移和六个维护副本的许可证/来源文件均保留。Git 历史、历史证据目录、target 和部署素材不进入交付包。

两个不同输出目录实际生成了字节相同的 ZIP，随后从 ZIP 解压到第三个目录。真正构建根为 `relocated/app`，只有它自身一个 workspace member；SDK 是 `relocated/sdk` 下的外部 path 依赖。Cargo metadata、构建命令、不可变实际可执行文件 SHA 与运行输出均记录在现场，不从原 E 盘 SDK checkout 取得库。

| Rust / 配置 | 独立构建运行 | 原 MySQL 冷认证 | 错误密码 | COMMIT 默认门禁 |
|---|---|---|---|---|
| 1.99 / default | 通过 | 通过 | 实际 1045 | 同版本默认编译拒绝 |
| 1.99 / expanded | 通过 | 通过 | 实际 1045 | 显式启用编译通过 |
| 1.85 / default | 通过 | 通过 | 实际 1045 | 同版本默认编译拒绝 |
| 1.85 / expanded | 通过 | 通过 | 实际 1045 | 显式启用编译通过 |

本期目标是 `x86_64-pc-windows-msvc`。expanded 开启模板全部转发 feature，包含原借用式 SeaORM ConnectionTrait。两版应用全目标/all-features 严格 Clippy 通过；实际 generic trait 约束保证应用自己的 rbatis/SeaORM 与 SDK 适配器兼容。默认 COMMIT 负向入口的参数在显式启用后能通过同一编译命令，排除了其他类型错误导致的假拒绝。

四个有效依赖图均只含一个对应维护副本实例，路径位于导出包内：sqlx-mysql、time、rbatis、rbdc、scraper、rbatis-macro-driver。它们不含 rsa。另一个实际独立应用仅依赖同一 SDK 而不声明根 patch，metadata 重新选中 registry sqlx-mysql 和 rsa 0.9.10，保留为真实负向依赖图；没有执行其 RSA 认证。

初次应用锁以 SDK 原锁为种子，唯一允许写锁的命令为 `initialize-app-lock`。消费者既有依赖的名称/来源/版本**组合**均原样保留，之后所有应用 Cargo 检查、构建、Clippy 都使用 `--locked`。同名 crate 的多个既有版本是合法组合，不能误用一个名称到单版本的映射判断漂移。

四个新建 MySQL 账号分别首次经正式 SDK 数据源连接固定 8.4.13 实例。透明记录器保存原 AuthenticationMoreData `01 04`、客户端公钥请求 `02`、原服务器公钥和实际 RSA 密文；没有注入公钥或终止 TLS。示例只在显式私有环境中关闭回环 TLS，实际连接、会话校验及关闭成功，错误密码均由服务器返回 1045。这些是连接/认证验收，不计作新的 AT 业务事务。

九项封装单测验证源字节/许可证、根 patch、可复现 ZIP、搬迁、拒绝覆盖/源内输出、脏输入及链接库存、文件/成员改写、重算清单后的穿越、ZIP 模式改写、无外层 ZIP 的解压目录和包内独立核验脚本。Git 库存在这些单测中隔离模拟；上述四个消费者构建和 MySQL 场景使用真实 SDK、Git 清单、Cargo 和数据库。缺失导出器、ZIP 模式未核对及解压目录缺少传输 ZIP 的真实红灯记录已保留，修复后九项通过。

独立核验器逐条从原 Git commit 的 blob 读取源码，与当前 SDK、ZIP 和逐文件 SHA 比较；检查实际工作区根、六项补丁来源、锁版本、实际二进制、COMMIT 编译结果及原认证包。新交付未改 SDK Rust 事务实现或 Java Undo，未重复完整工作区，不能产生新的全工作区测试统计。

历史目录 `024137`、`024225`、`024410` 分别保留解压核验、锁多版本误判、元数据读取未构建 Android 目标依赖时的失败。最终元数据检查显式对齐实际 Windows 主机；没有据此宣称 Android、Linux 或所有目标平台已通过。024602 的四个消费者曾通过构建/认证，但没有包内独立核验脚本；最终包新增该脚本并重跑完整矩阵。自有 MySQL 已停止，数据保留在独占 D 盘目录。

应用根集成路径已交付；普通子 crate 自动继承、crates.io 发布、全 registry 离线 vendor、安全审计、长期容量/证书运维、全部写入器、完整 V1/WP05/WP07 和后续阶段仍开放。

复核：`python -B tools/formal-source-junit/validate_sdk_consumer.py docs/phase-2/evidence/sdk-consumer/20261130_031627_13fb5aed`。
