# MySQL 消费者构建配置

正式 SDK 现在无条件要求维护驱动的 `SEATA_AUTH_PROFILE_VERSION = 1`。这是构建期集成检查：`MySqlOptions` 所在模块在所有功能配置中执行 const 断言。缺失标识会出现 E0425，其他数值版本会出现 E0080；不会先连接数据库再决定是否允许，也没有关闭此门禁的 feature 或环境开关。

这解决了[上一版消费者验收](evidence/sdk-consumer/README.md)中已观察到的行为：外部应用省略根 MySQL patch 时重新解析 registry sqlx-mysql/rsa，但旧 SDK 仍能构建。新检查要求应用使用正确维护副本；它不让 Cargo 自动继承依赖库的根 patch。

出现 E0425 时，保留应用根的六项维护 patch，并使用与新 SDK 配套的维护副本。推荐按[导出说明](sdk-consumer-guide.md)整体获取新 sdk/app，不能只更新 SDK crate 而仍指向没有标识的旧 fork。旧 fork 即使已有相同认证算法，也需要更新到显式声明兼容配置的版本。已编译的旧应用和数据库旧记录不会被这条编译检查改写。

出现 E0080 时，不应只修改常量数字使其通过。确认当前 SDK 要求的维护配置、源码 SHA、原补丁和许可证，使用经过验证的完整来源。这个常量是兼容性声明，不能证明任意第三方 fork 的来源或密码学安全。

本次仅在维护驱动导出常量、SDK 添加编译期要求；认证函数和依赖声明与基线逐字节一致，SQL/TLS/密钥边界、Java Undo、事务和提交 feature 均保持原语义。新增的 `auth-profile.patch` 与原 `auth-aws-lc.patch` 分开，来源清单声明三个实际修改文件，其余原文件继续按 SHA 核对。

验收使用 Windows Rust 1.99.0/1.85.0 真正独立的 Cargo 根，每版默认/扩展配置均覆盖漏配 SQLx patch、错误版本和正确配置；其他五项 patch 保持不变，避免用无关 MSRV/解析失败充当目标拒绝。对应契约见[构建门禁](mysql-driver-profile-contract.md)。完整生产发布、Linux、全部写入器及后续阶段继续独立验收。
