# mTLS 下的 RM host 客户端换证与 Pending 恢复

[正式契约](../../../phase-1/mysql-rm-host-renewal-contract.md)；[证据包](20261129_202756_17bd9127/)。延续既有宿主恢复与 Undo 摘要契约，不修改生产事务引擎、Java Undo 格式或默认业务 COMMIT 门禁。

同一根 CA 与服务端 SAN 下生成两套不同的客户端证书/私钥，Rust 正式 TLS 构造器核验两者 TC peer-trust binding 相同。原业务生产者 TM/RM 和第一宿主使用旧证书，第二宿主使用新证书。认证终结器先由真实 TLS 1.3 校验可信证书，再按明确允许的旧/新证书摘要放行原生字节。私钥只保留在 D:/codex-builds，证据包只保存公开证书、信任摘要和非秘密路径。

Rust 1.99 与 1.85 分别提交/回滚，共四笔真实原 Java TC 全局事务。rbatis 原事务持久提交业务、原 Undo、SHA-256 和阶段一见证。第一宿主收到原回调、同步 Pending 后被运行器杀死；Pending 通过同文件重开再次核验。第二宿主用新身份登记并接管原日志，在 Undo 被追加空格时 recover 失败且控制终态/业务不推进；恢复精确原字节后，第二宿主 PID 不变，原 TC 继续同一分支完成。提交业务仍为 11，回滚回到 10；最终日志重开 Completed=1/Pending=0，原 TC 和 Normal Undo 均清空。

每个 TLS 会话记录后端实际本地端口，与透明记录器接收端口一一对应。独立 verifier 按实际原生连接核验旧证书属于生产者及第一宿主，新证书只属于第二宿主；全部会话具有真实双向字节、无握手错误且已关闭。原 Begin/End/BranchRegister 均只一次，回调身份与原分支不变；原 Java parser 重读全部 Undo 镜像。新的证书不产生业务结束授权，原 TC 才是后续回调重试来源。

双版本全工作区各 895 passed / 424 ignored；本场景的四次恢复和证书夹具导出已显式执行。client/host 严格 Clippy、两种功能下的生产者测试编译、TLS 夹具严格 Clippy、正常宿主依赖图与格式检查通过。

运行 `python -B tools/formal-source-junit/native_rm_host_recovery.py --tls-renewal`；核验 `validate_rm_host_recovery.py --evidence <包路径>`；回归 `rm_host_recovery_regression.py --evidence <包路径>`。历史包需使用对应提交源码。

场景允许旧/新可信客户端身份在交接期共存，是重启换证，不是证书吊销、到期、根迁移或无中断热换证。使用显式认证回环终结器，原 Java TC 自身仅监听回环。数据库仍使用回环 TLS 例外；数据库 TLS、生产证书分发/吊销、权限、长期负载、Linux 及完整生产与 Phase 5–7 门禁继续开放。
