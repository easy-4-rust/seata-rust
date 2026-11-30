# 独立消费者 SDK 导出

事实源：原架构的 Phase 3 V1 稳定性/生产交付及 WP07、SQLx 认证维护补丁明确保留的消费者集成门槛。当前为既有项目增量，不初始化规格工具。

1. 提供无网络、无安装、无发布副作用的导出 CLI。读取当前仓库真实显式 workspace 成员、六项根 path patch 及已跟踪文件，只导出 SDK 源码闭包、迁移和完整上游许可证/补丁来源文件；不夹带 Git 历史、target、部署凭据或海量历史验收快照。拒绝脏 SDK 源码、未合并索引、链接/越界输入、源目录内输出和任何已有输出路径，不覆盖用户文件。
2. 同包生成一个位于 SDK workspace 外的独立应用根。它必须明确声明全部六项根 patch、使用相对 SDK 路径并带 Rust 1.85/edition 2021/resolver 2。直接引用正式 TM/Client/MySQL/rbatis/SeaORM，保证消费者自己的 rbatis/SeaORM/SQLx 使用相同依赖实例；不能靠父仓库或命令行临时 patch 才成功。
3. 保留实验提交默认关闭；消费者只有显式启用转发 feature 才可使用有变化 COMMIT。示例默认离线运行公开上下文 API 和原 ORM trait 约束；显式私有测试环境可运行真实 MySQL 连接/会话检查，不把构建成功当作事务已完成。
4. 导出原字节、Git 来源和源码树 SHA，生成逐文件 SHA 清单及固定 ZIP 元数据。相同输入生成字节相同的 ZIP，整体搬迁到另一个独立目录后仍能构建。只读核验必须拒绝文件改写、缺失/多余成员、路径穿越、链接和 ZIP 内容不一致。
5. 以独立消费者实际 metadata/构建/运行证明两套 workspace 不同、SDK 与六项补丁路径全部来自导出包，解析图不含 rsa。初次以 SDK 原 Cargo.lock 为版本种子，为消费者生成应用锁；之后全部使用 --locked，核对既有依赖版本不漂移。Rust 1.99/1.85 分别覆盖默认及显式扩展 feature，实际拒绝未启用的 COMMIT API，并运行真实 MySQL 认证/会话探针。
6. 此交付是显式应用根集成方案，不声称单个 path/git/registry 依赖自动继承 patch，也不发布 crates.io 或宣称完整供应链/生产安全通过。根 SDK Rust/Java Undo/事务行为保持原样；完整写入器、生产部署、WP05/WP07 与后续阶段继续原门禁。

后续[显式宿主部署材料](sdk-host-deployment-contract.md)新增 `--with-host-deployment`，默认范围保持。导出计划形成后、输出目录创建前再次核对 HEAD 和已选源状态，拒绝已观察到的源变更；不把这次复核描述为文件系统事务快照。[实际验收](evidence/sdk-host-deployment/README.md)包含 17 项打包回归、重复 ZIP、搬迁后双版本 Windows/GNU 宿主构建/CLI 及独立 Git 原对象验证，不包含数据库事务或生产服务部署。
