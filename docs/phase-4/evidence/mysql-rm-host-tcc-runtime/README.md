# 正常 TCC 宿主原 TC 运行现场

当前完整 Windows 矩阵位于 [20261130_222813_a7534955](20261130_222813_a7534955/result.json)，对应[显式 TCC 绑定契约](../../mysql-rm-host-tcc-contract.md)。使用固定原 Java TC/JDBC、真实 MySQL、两版 Rust PE；TC 未加载测试补丁，回环转发器只记录原字节。

矩阵包含 Rust 1.99/1.85 × 提交/回滚 × 正常/强杀接管，共八笔全局事务、十六个原分支。每笔同时绑定静态动作和启用上下文协议的动作。独立阶段一进程只执行一次 Begin、两次登记和 Try，关闭自身 RM 后，由正常 `MySqlRmHost::start_tcc` 接收二阶段回调。

每个首宿主实际经历 Fence/020 结构改写后的 503、恢复后的 200，共三十二次状态切换。四个恢复场景锁住原业务行，观察 Pending 后强杀首宿主，关闭后读取实际 CRC 日志；新进程打开同一日志并恢复原分支。最终日志在原 Pending 后追加 Completed；原 XID、分支、参数、Fence 及业务终态与原 TC 报文独立比对，不重放业务 Try 或全局结束。

```powershell
python -B tools/formal-source-junit/verify_tcc_host.py docs/phase-4/evidence/mysql-rm-host-tcc-runtime/20261130_222813_a7534955
python -B tools/formal-source-junit/tcc_host_controls.py docs/phase-4/evidence/mysql-rm-host-tcc-runtime/20261130_222813_a7534955
```

十一种篡改先重算证据目录摘要再验证，包括原回执/回调模式、健康结果、进程身份、业务物理结果、有效 CRC 的错误日志状态、重放 Begin、替换 Pending、范围夸大及未清理容器；须因各自语义错误拒绝。源码、原始 SQL HEX、报文、日志和进程结果归档，实际二进制与自有数据库目录保留在 E 盘。

早期包保留普通方向验证及失败诊断：首轮尝试读取 Windows 独占打开的日志被拒绝；随后锁住 Fence 行的方案阻塞动态身份预检，未达到 Pending。最终使用原业务行锁，不修改生产恢复规则或 TC。早期现场不能作为当前完整矩阵的证据。

本矩阵使用明确的回环明文测试配置及自有 root 数据库账号，不代表 TCC 最小权限/TLS/长负载或任意业务动作验收。Linux TCC、现有 AT/XA 实际事务回归、完整 WP05/WP07/Phase4 和 Phase5–7 保持开放。

补充诊断：连续场景共用应用标识会使原 TC 选择前序残留通道；每个独立场景现使用唯一、符合原 application_id 列长度的应用标识，该场景生产者与两个接管宿主仍保持完全相同的身份。过长标识导致 FailedStore 的实际失败亦保留。原 TC、业务回调和恢复规则没有为夹具改写。
