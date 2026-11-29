# 正常宿主 ready 前真实日志 I/O 故障

对应 [契约](../../../phase-1/mysql-rm-host-startup-io-contract.md)。沿用正常可执行程序、原 Java TC、真实 MySQL 及原分支，不引入替代 TC。新增 `structured_log_io` 仅用于文件任务实际 Io 错误，保留首次观察时间、固定阶段/类别/OS 码及确认前缀；不输出路径、原错误、正文或凭据。容量失败及关闭日志时的既有 JSON 字段保持。

| 执行包 | 结果 |
|---|---|
| [Rust 1.99](20261130_071223_90cbfb6f/result.json) | 原 TC 提交/回滚各一笔，两次 ready 前 flush / FileTooLarge / errno 27 |
| [Rust 1.85](20261130_071223_13731630/result.json) | 同上；官方隔离 GNU std 输入摘要保留 |
| [旧版对照](20261130_070931_3c32a644/result.json) | 两方向退出并完成原分支，但缺少 I/O 细分诊断；不声称旧版存在资源泄漏 |
| [检查与反例](audit/negative-controls.json) | Windows 各 10 passed / 2 ignored，Windows/GNU 各版本严格 Clippy；八项重算目录摘要反例全部拒绝 |

中间宿主同时登记 TM/RM，只暂扣原 TC 的一次 TM 回复，RM 原回复和原回调正常转发。实际非 root PID 1 使用零 capabilities、no-new-privileges、只读根/配置以及独占可写日志目录；内核文件大小上限为零并忽略 SIGXFSZ，8 MiB 应用预算保持。Linux 的 [RLIMIT_FSIZE/SIGXFSZ/EFBIG 规则](https://man7.org/linux/man-pages/man2/getrlimit.2.html)及 Docker 的 [ulimit 参数](https://docs.docker.com/reference/cli/docker/container/run/)是该故障机制的依据，实际 limits/status/文件权限均独立保存。

四次诊断都在释放 TM 回复之前观察到原任务 flush 失败，已写/已同步记录和确认字节均为零，实际文件为空且权限 0600。错误不表示未知尾部可安全重放。无外部停止信号、无 started/clean stopped，退出 1；独立数据库观察账号连接为零，原 Pending 日志、改写 Undo、业务值及控制状态保持。恢复原 Undo 后后继正常宿主完成相同 xid/branch，原 Java Undo parser 继续通过。正常前后宿主未启用文件日志，此次明文回环故障夹具不计入 mTLS 或最小数据库授权组合验收。

最初 [失败夹具](20261130_070455_ae76dda0/cleanup.json)保留：原 TC 尚在等待被强杀前代的 15 秒回调预算，探针原 10 秒等待过短。调整为 25 秒并保留真实超时/重试，未改原 TC 或合成回调。1.85 回滚时原 TC 还把前代 End 响应发送给同应用的新 TM；原帧保留，验收器确认探针只发出登记请求，没有新建或结束事务。

重验绿色包：

```powershell
python -B tools/formal-source-junit/validate_linux_host_startup_io.py docs/phase-2/evidence/linux-host-startup-io/20261130_071223_90cbfb6f
python -B tools/formal-source-junit/validate_linux_host_startup_io.py docs/phase-2/evidence/linux-host-startup-io/20261130_071223_13731630
```

验收核对当前产品全部输入、实际 ELF/编译器、原帧、内核约束和目录摘要；依赖运行时 D/E 原夹具。旧版源码逐 Git blob 对照 bb9adf266fb51b5cb61ddb5a8fc26b4f0ee717da，旧 ELF 在 D 盘保留，见 [红色输入审计](audit/red-source-verification.json)。旧包不冒充当前产品重验结果。audit 保存实际脚本、双版本测试及构建日志和验证器快照。

本项已补齐启动中日志 I/O 可观察性；无限阻塞 I/O、轮转/留存、远端采集、独立主机/systemd、长期负载与完整 WP05–07、Phase 5–7 仍开放。
