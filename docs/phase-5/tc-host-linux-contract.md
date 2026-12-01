# Phase 5：GNU Linux 独立 TC 宿主验收

延续宿主与 mTLS 契约，使用既有 GNU 工具链、标准库和固定缓存镜像，不安装或更新组件。

1. 双 Rust 1.99/1.85 交叉构建真实 ELF；记录编译命令、实际来源、GNU 标准库/链接器及制品 SHA。测试在 Ubuntu Linux 运行，不能用 Windows 结果替代。
2. 测试材料仅写入显式的 Linux 挂载目录（宿主 D/E），校验清理目标归属；被测可执行文件显式映射，不能使用编译时 Windows 路径。生产源码/配置契约不因测试平台而改变。
3. 实际运行现有存储、锁、恢复、调度、原生请求、mTLS 和进程用例，保留每项数据库重置及独立物理快照。执行 Linux 静态配置/通道单元及集成测试，ignored 不算通过。
4. 子进程实际接受 SIGINT/SIGTERM；另外以独立 TC 为容器 PID 1 外部发送两种信号，核对 ready PID=1、成功停止/退出及同库重开。检查 owner 标签、固定镜像、容器状态和清理，不向无关进程发送信号。
5. 在已持久化 Committing/原分支/行锁后实际 SIGKILL TC，原 TM 必须报告原 XID 的 UnknownOutcome。保持原 RM/日志和数据库，重启同配置 TC，等待原 XID 完成并释放锁；计数资源只执行一次，独立重开 RM 日志核对 Completed。该用例不等于真实业务 SQL、RM 同时崩溃或元数据 COMMIT 丢响应验收。
6. 独立 SQL 与执行来源审计通过才记录结果；保留 Windows 回归。Java/Go、生产远程发布、数据库 TLS/窄授权、证书运维、完整协议/模式与 Phase 6–7 继续开放。
