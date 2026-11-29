# 维护驱动构建门禁

[契约](../../mysql-driver-profile-contract.md)、[配置说明](../../mysql-driver-profile-guide.md)、[最终编译矩阵](20261130_030437_fcefbf7d/result.json)、[正式回归](20261130_030437_fcefbf7d/regression/result.json)。本项修复漏配根 SQLx patch 时 SDK 仍可静默构建的实际缺口。

维护驱动导出 `SEATA_AUTH_PROFILE_VERSION = 1`，正式 SDK 的 MySqlOptions 模块无条件以 const 断言要求它。无功能开关或运行时退回路径。这个标识仅表达维护配置兼容性，不是任意 fork 的安全证明或来源签名。

| Windows Rust | SQLx 配置 | default | expanded |
|---|---|---|---|
| 1.99.0 | 根 MySQL patch 缺失 | E0425 拒绝 | E0425 拒绝 |
| 1.99.0 | 维护版本 2 | E0080 拒绝 | E0080 拒绝 |
| 1.99.0 | 正确版本 1 | 通过 | 通过 |
| 1.85.0 | 根 MySQL patch 缺失 | E0425 拒绝 | E0425 拒绝 |
| 1.85.0 | 维护版本 2 | E0080 拒绝 | E0080 拒绝 |
| 1.85.0 | 正确版本 1 | 通过 | 通过 |

十二项使用真正独立的 D 盘应用根。其他五项 patch 保持正确，metadata 记录真实来源；缺失用例选择原 registry sqlx-mysql 0.8.6，错误版本用例仅在独立驱动副本将常量 1 改为 2。正确版本使用正式维护源。所有 Cargo 编译均在已解析的应用锁上执行，失败必须匹配原 SDK 标识/const 错误；不把下载失败、MSRV 或其他类型错误算作拒绝。

双版本正式 `--workspace --all-features` 各 **927 passed / 433 ignored**；受影响 MySQL 包的全目标/all-features 严格 Clippy、默认全目标编译通过。忽略项不计实际运行。本次仅增加构建要求，认证函数与依赖声明对比 `eeaf680b1` 逐字节不变；独立核验器剥离新增 const 后比较整个 MySqlOptions 和驱动库文件，确认其他运行逻辑未改。维护来源清单更新为三个实际修改文件，原始文件 SHA/许可证保持，新增 diff 单独保存。

历史 `030230` 记录真正红灯：旧 SDK 的缺失配置构建返回 0，未被目标测试接受。`030321` 编译矩阵虽然通过，但来源清单尚未更新，保留为非最终运行。最终矩阵、源码与回归以上述 `030437` 为准。

源码修复提交后，按导出器的“SDK 源码必须已提交”约束重新完成[新 SDK 消费者交付](../sdk-consumer/README.md)，包含默认/扩展构建运行、冷认证、错误密码与独立来源核验。构建门禁不降低原 TLS/密钥要求，不改 Java Undo、持久化/回调/旧记录或默认 COMMIT 特性，不代表 registry 已发布或完整生产门槛完成。

复核：`python -B tools/formal-source-junit/validate_mysql_driver_profile.py docs/phase-2/evidence/mysql-driver-profile/20261130_030437_fcefbf7d`。
