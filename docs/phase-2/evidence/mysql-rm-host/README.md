# MySQL RM host 首期运行验收

[宿主契约](../../../phase-1/mysql-rm-host-contract.md)；[工作区示例及部署参数](../../../../examples/mysql_rm_host/README.md)；[实际证据包](20261128_231405_2076ff3b/)。

新增可运行宿主包，拥有原 MySQL 管理器、专属日志、统一客户端和认证探针。静态文档/环境引用/材料校验完成后，启动使用有界事务核验资源、TINYINT、完整 JDBC 绑定，再登记 RM。关闭首先撤销就绪，独立清理客户端、探针、数据库；不提供业务 DML，不打开默认 changed-COMMIT 功能。

原 Java TC JAR 及依赖摘要固定，MySQL 使用已有固定镜像。Rust 1.99/1.85 各九个真实进程场景通过：正常 stdin 停止、EOF、非法命令、默认 stdin 不影响存活、被杀后重开、绑定错误在连接 TC 前拒绝、指标端口占用清理、登记超时清理、专属日志再次重开。正常进程检查了实际 HTTP 存活/就绪/令牌拒绝及监听关闭；正常退出有 schema 1 的 clean stopped 事件。两个版本各七组原 RM 登记请求与原 TC 确认逐帧核验，无业务全局/分支/锁/Undo 行。

每个场景分别记录透明代理。普通场景不接受帧错误；主动杀死进程的场景允许其本连接上至多一个 Windows ConnectionResetError(10054)，仍逐帧核对完整登记与确认。未忽略其他场景或不完整帧错误。

双版本全工作区各 895 passed / 422 ignored，宿主默认进程测试、宿主及 MySQL 严格 Clippy、全部宿主目标 check、Windows release 构建与实际 help/version 通过。发布二进制摘要与输出保存在 regression 目录；Linux 未验证。`validate_rm_host.py` 独立核验 catalog、源码/依赖、范围、18 个场景、实际原帧和结果；历史包须使用对应提交的源码核验。

此包只验收宿主启动/关闭和部署绑定入口。现场显式使用本机 TC 明文与 MySQL 回环 TLS 例外，不代替宿主 mTLS 材料/握手及证书轮换联试。当前日志重开场景没有 Pending 业务分支，不能证明同一分支恢复，也没有新做 Java Undo parser 或改写摘要恢复联试。原 TC Pending 接管、杀死后恢复、拒绝改写 Undo 和恢复原字节继续完成均按宿主契约继续实施；完整 WP05/WP07、生产发布和 Phase 5–7 保持开放。
