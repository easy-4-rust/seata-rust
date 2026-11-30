# SQLx MySQL 0.8.6 认证维护补丁

此目录是明确的本地维护副本，根 Cargo 使用 `[patch.crates-io]` 选择它；不是上游已发布修复。原 crate 压缩包 SHA-256、原 Git 来源及所有原文件哈希在 `upstream-manifest.json`。原 MIT/Apache 许可和原实现保留；vendored 原代码不作为 Java 对象迁移成果计数。

认证实现仅修改活动 `Cargo.toml` 和 `src/connection/auth.rs`：以 aws-lc-rs 1.19.0 的受维护 OAEP/SHA-1/MGF1-SHA1 接口替换旧 rsa/rand 认证依赖，使用 pem-rfc7468 解析 SPKI 公钥；保持 nonce XOR、NUL、TLS 分支、原协议和原 4096 位上限。新后端明确拒绝不足 2048 位的键，不回退到旧 RSA 或明文。独立补丁文件为 `auth-aws-lc.patch`。

`src/lib.rs` 另导出 `SEATA_AUTH_PROFILE_VERSION = 1`，SDK 无条件要求它，缺失或不兼容时拒绝构建，避免外部消费者漏配根 patch 后静默使用 registry 版本。新增代码独立记录在 `auth-profile.patch`，不改变认证包或算法。标识只是维护配置兼容性声明，不是任意 fork 的安全证明或来源签名；原 SHA/许可证及补丁审查继续保留。

Rust 1.85 基线保持不变。Windows 非 FIPS 使用上游预生成 NASM 对象；需已有原生 C/C++ 编译器，不静默安装工具，不宣称 FIPS。构建后的实际认证、错误输入、TLS 与正式 AT 验收要求见 [契约](../../docs/phase-2/mysql-rsa-auth-replacement-contract.md)。

`src/connection/mod.rs` 另提供显式 `close_with_peer_eof`：在调用方期限内排空原结果、发送原 COM_QUIT，等待对端 EOF 后释放本地连接，避免辅助元数据会话总由客户端先关闭。默认 `Connection::close` 及 `close_hard` 行为保留，其他网络错误和 QUIT 后意外字节不作为正常 EOF。此入口不证明业务提交或 TLS 双向 close_notify；由当前约束、Undo 和恢复表的已结束辅助会话显式使用。独立补丁为 `peer-close.patch`；认证实现、算法和依赖未变，验收见[关闭契约](../../docs/phase-2/mysql-metadata-peer-close-contract.md)。

`enable_peer_eof_close` 只给当前物理连接显式 opt-in。`src/connection/establish.rs` 将标志初始化为 false；默认调用保留原关闭行为。Seata 自有池成功初始化后启用它，仅在无事务、无待读结果、无待发数据时由 `Connection::close` 选择对端 EOF 路径；活动/取消/未知状态保持快速关闭，`close_hard` 不变。此补充属于[自有池关闭契约](../../docs/phase-2/mysql-owned-pool-peer-close-contract.md)，不允许将未知连接放回池。
