# 正常宿主 Windows 早到停止事件

对应[事件契约](../../../phase-1/mysql-rm-host-windows-signals-contract.md)，实现提交 `6bce1c9d78be97efeb492ffd544ba5769e95538e`。ProcessControl 在构造返回前同步安装 Windows Ctrl-C/Ctrl-Break 接收器，保留首次 wait 之前的事件；取消等待后继续使用同一拥有者。Unix 继续保存 SIGINT/SIGTERM；意外关闭的信号流返回原静态 signal_wait 错误。

## 实际验证

| 证据 | 结果 |
|---|---|
| `20261130_132057_4cd6b99b` | 两版 Rust 各编译旧宿主路径并运行 Ctrl-C/Ctrl-Break：四个自有隐藏控制台子进程均在首次 wait 放行前的事件场景失败，实际退出码为 Windows `STATUS_CONTROL_C_EXIT`。归档生产源与基线提交 `b4e11f03b` 逐字节核对。 |
| `20261130_132340_451ccf0e` | 最终 Windows 独立验收包：两版各两种首事件，四个子进程均通过。每个进程先在首次 wait 未轮询时接收真实 OS 事件，再取消等待并以另一种事件完成。记录原 PID、真实编译器、PE 摘要、隐藏独立控制台、事件 API helper 退出及最终断言。 |
| `../host-early-signals/20261130_132921_1af92b86`、`../host-early-signals/20261130_132924_b4a7b276` | 两版 GNU 的 SIGINT/SIGTERM 四项真实容器回归通过；每项还验证取消后的接收器复用。实际 ELF、内核 PID、镜像、网络、退出和清理通过核对。执行的是 E 盘独立保留副本，不依赖可能被后续 Cargo 编译覆盖的目标文件。 |
| `audit/evidence-controls.json` | 八项重算 catalog 后的证据篡改均拒绝；原包前后仍通过。覆盖送达顺序、第二事件、PID、二进制、控制台、取消复用、编译器及版本覆盖。 |
| `audit/validation.json` | 两版宿主包各 11 passed / 0 failed / 3 ignored，Windows/GNU 宿主全目标严格 Clippy 通过。真实 OS 入口单独执行，不用默认忽略测试或静态检查代替。无数据库或原 TC 事务，本轮未重跑完整 workspace。 |

`20261130_132133_ab771a83` 是补齐编译器/构建命令记录前的首次绿色探索包，不计入最终独立验收。Unix 早期两次回归也保留为历史执行记录，最终验收使用上表的独立保留 ELF 包。

控制器只附着本次自有隐藏控制台，发送 Windows 原生事件，不向 Codex 或其他控制台广播。Windows 时间源可能让 helper 返回与放行记录落在同一个时钟 tick；源绑定控制器在 helper 成功返回后才创建首次轮询放行文件，因此验证因果顺序，不宣称纳秒级送达间隔。不同等待期间的两种事件及实际完成文件另行交叉核对。

## 重放

```powershell
python -B tools/application-signals/host_windows.py
python -B tools/application-signals/verify_host_windows.py docs/phase-2/evidence/host-windows-signals/20261130_132340_451ccf0e docs/phase-2/evidence/host-windows-signals/20261130_132057_4cd6b99b
python -B tools/application-signals/host_windows_evidence_controls.py docs/phase-2/evidence/host-windows-signals/20261130_132340_451ccf0e docs/phase-2/evidence/host-windows-signals/20261130_132057_4cd6b99b E:/codex-builds/host-windows-controls-new
```

第一条产生新现场，后续验证应使用实际输出目录；scratch 必须不存在。`--expect-red` 仅用于旧实现或经审查的故障实现，不能用于正常源码的通过认证。独立验证要求当前源与最终包一致，并保留旧基线 Git 对象用于来源核对。Unix 的构建、运行器与实际输出保留在归档目录及交付 audit。

该改动不处理 Windows 服务控制管理器、注销/系统关机宽限期或无限阻塞 I/O，不承诺每次连续事件独立交付，也不将第二事件解释为强杀。事务终态、Pending、Undo/SHA、协议、依赖和默认 COMMIT 门禁不变；完整宿主/原 TC 生命周期、生产服务部署与全计划验收仍开放。
