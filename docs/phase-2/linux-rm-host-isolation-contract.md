# Linux 正常宿主运行权限隔离

延续 WP07 部署和宿主恢复契约。正常 RM 宿主以 UID/GID 65532 运行，移除全部 Linux capabilities，启用 no-new-privileges 和只读根文件系统；程序、配置、TLS 材料只读挂载，只有独立分支日志目录可持久写入。不得将测试生产者或管理控制器的权限视作正常宿主权限。

实际 /proc/1/status 必须证明 UID/GID、CapEff/CapPrm/CapBnd 为零和 NoNewPrivs=1。真实同身份进程对根文件系统、宿主配置、数据库私钥及 TC 私钥的追加打开均须拒绝；分支日志目录须允许创建、同步和删除独立探针文件。不能只依据 Docker 创建参数宣称生效。

双 Rust 1.99/1.85 保留原 Java TC、MySQL TLS/X509、TC mTLS 及续期组合：Pending 后 SIGKILL 137，第二宿主在同一日志恢复，改写 Undo 被拒绝，恢复原字节后同分支完成，SIGTERM 0 并释放连接。原 Java Undo 格式与默认实验提交门槛保持不变。

此项验证容器内正常宿主 OS 权限，不代表 Docker daemon rootless、所有容器隔离、独立物理主机/systemd 或数据库最小授权组合完成。后续完整生产、长期负载及 Phase 5–7 范围保留。开发与私钥文件只落 D/E。

启动前由独立部署控制器为该次现场的日志目录与既有日志文件设置 65532 所有者；正常宿主不获取 chown 或其他管理权限。既有 root 所有日志未经交接不得假定非 root 宿主可恢复；必须记录实际失败和交接后的恢复验证。
