# Linux 正常宿主非 root、只读配置与原事务恢复

对应 [运行权限契约](../../linux-rm-host-isolation-contract.md)，延续 WP07，未改变生产 Rust、依赖锁、Java Undo 格式或默认实验提交门槛。

实际现场：[Rust 1.99](20261130_052615_90eaac38/result.json)、[Rust 1.85](20261130_052723_859ac715/result.json)。每版执行原 Java TC/MySQL 下的提交、回滚两笔，共四笔全局事务。正常宿主使用 UID/GID 65532、全部 capabilities 移除、no-new-privileges、只读根文件系统和 128 的 PID 上限。程序、配置与证书材料只读挂载，独立日志目录可写。

八个正常宿主的真实 `/proc/1/status` 均确认四个 UID/GID 为 65532、CapEff/CapPrm/CapBnd 为零、NoNewPrivs 为 1。每个宿主实际尝试追加打开根路径、宿主配置、数据库客户端私钥和 TC 客户端私钥，合计 **32 次写入拒绝**；另有 **8 次日志目录创建、同步、删除探针通过**。核验同时检查 Docker 参数、挂载和实际输出，不以创建参数代替内核行为。

首次现场 [20261130_052445_e16eeed3](20261130_052445_e16eeed3/runner.py)实际在 `journal_open` 拒绝启动：既有日志由 root 创建，非 root 进程不能接管。随后在宿主启动前，由独立部署控制器为该次日志目录及文件交接所有者；正常宿主没有 chown 权限。失败日志与 [独立失败核对](audit/failed-owner-handoff.json)保留，不计为完成的事务。早期测试代码的 PathBuf 借用编译错误也保留在 audit，已改用拥有式路径克隆，未放宽 lint。

最终两版均验证 Pending 后 SIGKILL 137，第二宿主读取原日志并使用续期证书；合法 JSON Undo 改写导致原 TC 回调失败，恢复原字节后同 PID、同 XID/分支完成。1.99 提交/回滚失败回调分别 6/2 次，1.85 分别 7/1 次，其后各一次成功。每版各两次 SIGTERM 0、原 Java parser 两例、日志前缀保留与连接释放通过；各 10 个认证 TLS 会话、65 次拒绝和既有五种 TC/五种数据库拒绝通过。

每版实际构建的 GNU 测试目标严格 Clippy 通过，源码和运行起止摘要一致。Windows transport 各 9 passed / 5 ignored 与严格检查来自前一轮的一次实际执行，以 shared-windows-checks.json 明确复用；不是本轮重复执行，也没有重新宣称全工作区测试。

独立核验在各现场的 audit/independent-validation.json。其中 catalog_sha256 指加入最终审计文件前的输入摘要；封存后的摘要在 [最终目录索引](audit/final-catalogs.json)。[六项证据反例](audit/negative-controls.json)先验证未修改的 D 盘副本通过，再分别修改 CapEff、NoNewPrivs、UID、私钥写入结果、日志可写结果或实际探针命令，重算 catalog 后全部拒绝。

复验与复现：

```powershell
python -B tools/formal-source-junit/validate_linux_rm_host_isolation.py docs/phase-2/evidence/linux-rm-host-isolation/20261130_052615_90eaac38
python -B tools/formal-source-junit/validate_linux_rm_host_isolation.py docs/phase-2/evidence/linux-rm-host-isolation/20261130_052723_859ac715
python -B tools/formal-source-junit/linux_rm_host_recovery.py --isolated-host --tc-mtls --database-tls --version 1.85 --build-json <三目标构建.jsonl> --build-log <构建.log>
```

各 audit 保存实际构建及 Clippy 脚本，Rust 1.85 使用前轮固定摘要的 E 盘隔离 GNU 标准库，不安装或改写工具链。运行选项依据 [Docker 官方运行文档](https://docs.docker.com/engine/containers/run/)，但通过结论来自上述实际内核与拒绝记录。所有开发及私钥文件在 D/E，所有带本次标签的容器已经移除。

边界：只验证正常宿主 OS 权限；生产者、MySQL、原 TC、侧车和控制器没有冒充同一隔离等级。数据库账号本轮仍使用既有 TLS 组合账号，完整最小授权组合、Docker daemon rootless、独立主机/systemd、生产侧车发布、证书全生命周期、长期负载及 WP05–07/Phase 5–7 继续开放。
