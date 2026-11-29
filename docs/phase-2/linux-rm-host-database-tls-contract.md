# Linux 宿主恢复的数据库 TLS 组合

延续 Linux 正常 RM 宿主恢复与既有宿主数据库 TLS 契约，仍以架构计划、V1 清单 WP07 为准。仅扩展验收工具，不修改生产 TLS 策略、事务或首期范围。

在真实 Linux/MySQL 中强制 secure_transport 和 TLS 1.3；正常宿主两代使用不同 REQUIRE X509 账号，明确配置 CA、服务器 IP 身份及客户端证书。原 Linux Java TC 使用 VERIFY_IDENTITY 和私有运行目录中的信任库；原 rbatis 生产者与其观察连接启用已有 CA 验证配置。MySQL 管理连接仅用于夹具控制，不冒充业务连接身份。

五种真实错误配置必须启动原正常功能 Linux ELF 并退出于 database_connect：错误根、错误 SAN、缺失客户端证书、无关客户端证书、错误口令。不得输出 started，也不得联系被动 TC 陷阱。正常配置必须完成原 TC 提交、回滚两笔强杀重启/摘要拒绝/原字节恢复/原分支成功与 SIGTERM 清理。

通过原 MySQL init_connect 的 DEFINER 观察过程记录宿主每次实际连接的 CONNECTION_ID、账号、Ssl_version 和 Ssl_cipher；不能用旁路管理员连接替代。强杀后先释放原数据库屏障，再有界等待独立 performance_schema 查询确认该宿主账号连接释放，不能把客户端进程死亡等同于服务端阻塞查询立即结束。第二宿主干净关闭后同样有界核验。私钥和信任库只留 D 盘，证据只含公开证书及摘要。

本增量不授予生产最小权限或证书轮换的完成声明，不覆盖 TC mTLS、Rust 1.85 Linux、独立主机/systemd、所有发行版与长负载；完整 WP07/Phase 5–7 保持开放。
