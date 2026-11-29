# MySQL RM host 的实际 mTLS 接入

[正式验收契约](../../../phase-1/mysql-rm-host-tls-contract.md)；[现场证据包](20261129_201653_78371568/)；[宿主](../../../../examples/mysql_rm_host/README.md)。

Rust 1.99/1.85 各十八个真实进程场景，共三十六例。正确 DER 文件经宿主入口加载后，实际 TLS 1.3 双向握手成功，服务端核验精确客户端证书摘要，之后才连接回环原 Java TC。原 RM 登记与原 TC 确认逐帧读取，认证 HTTP 探针、stdin 正常/EOF/非法停止、默认不读 stdin、被杀后日志重开、绑定错误、指标端口占用及启动超时清理均通过。

三类真实握手拒绝：错误 SAN、错误信任根、未受信客户端身份。每个实际 TCP 接受都有服务端 wrap_socket 握手失败记录；原生字节转发为零、原 TC 前置代理连接数为零、没有登记帧或成功启动事件，未回退明文。记录握手错误类型、原因及证书校验码。1.99 未受信客户端场景的十八次接受中，十七次明确证书签名校验失败，最后一次在启动期限结束时为握手 EOF；该 EOF 不计作证书校验失败证据。六类材料错误（私钥缺失、非法 DER、证书/私钥不匹配、根文件超限、空根、总量超限）均返回静态配置错误且没有 TLS 会话。后续正确配置能够重开同一日志。

这是显式部署模型：宿主 mTLS → 自有认证回环终结器 → 透明记录器 → 固定原 Java TC 的回环连接。原 TC 本身没有被描述为启用了 TLS；终结器不合成登记或业务响应。MySQL 继续使用显式回环 TLS 例外，此包不证明数据库 TLS。所有生成私钥仅存于 D:/codex-builds 的自有夹具目录，Git/证据包仅包含公开证书与摘要、非秘密材料路径。

双版本工作区各 895 passed / 423 ignored，宿主/MySQL 严格 Clippy、默认宿主测试、全部宿主目标 check 和 Windows release 构建及实际 help/version 通过。默认宿主不启用实验性业务 COMMIT。本包无业务事务；Pending/Undo 改写恢复由[既有独立现场](../mysql-rm-host-recovery/README.md)证明，不将本包计为 TLS 下的恢复验收。

运行 `python -B tools/formal-source-junit/native_rm_host.py --tc-tls`；独立核验 `validate_rm_host.py --evidence <包路径>`；回归 `rm_host_regression.py --evidence <包路径>`。历史包需在对应提交源码下验证。证书更新/吊销、生产代理运维、权限撤销、持续负载、Linux、完整 SQL/写入器和生产总门禁继续开放。
