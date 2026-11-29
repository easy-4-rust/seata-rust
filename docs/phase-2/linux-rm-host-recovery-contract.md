# Linux 正常 RM 宿主强杀与原 TC 恢复验收

延续 V1 清单 WP07、原 RM 宿主恢复契约及 Linux/MySQL 增量，不修改生产功能、首期范围或默认有变化提交门槛。

Rust 1.99 GNU ELF 的正常功能宿主、现有 rbatis 生产者、固定原 Java TC 与 MySQL 必须实际运行于 Linux 容器。生产者可显式启用实验提交；宿主单独构建且 MySQL 依赖不启用该特性。分别覆盖原 TC 提交与回滚方向。

先核对真实阶段一业务、原 Undo/SHA、原 TC 分支和锁。第一宿主持久写入 Pending 且阻塞于原数据库屏障后，控制器核对本次所有权和内核 PID，再发送 SIGKILL；必须观察退出 137、非 OOM、原日志可重开且 Pending 保留。第二宿主使用同一二进制、配置和日志，内核 PID 必须不同。原 TC 对改写的合法 Undo 重试必须失败且不能推进业务/摘要/终态。恢复原字节后，同一宿主、同一 XID/branch/resource 必须完成原 TC 重试和持久 Completed；不得重放 Begin、BranchRegister 或全局结束请求。

封存真实原始帧、Docker PID/镜像/挂载/退出状态、数据库快照及原日志前缀。第二宿主通过真实 SIGTERM 有界关闭，认证 HTTP 探针关闭，生产者重开日志确认 Completed；原 Java parser 必须能读取并语义重编码原 Undo。

数据、日志、配置和临时产物绑定 D/E；使用现有 GNU 目标、Zig 与镜像，不安装工具。透明帧记录器及控制器运行于 Windows，通过回环 Docker Desktop 转发，不声称所有测试辅助组件均为 Linux。Rust 1.85 Linux、mTLS/数据库 TLS Linux 组合、独立主机/systemd、多发行版和长负载仍开放，不能据此关闭完整 WP07 或后续 Phase 5–7。
