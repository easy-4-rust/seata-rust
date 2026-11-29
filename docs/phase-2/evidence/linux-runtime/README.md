# Linux GNU 组件运行与真实信号

对应 [WP07 增量契约](../../linux-runtime-contract.md)。本轮未修改生产 Rust、事务实现或默认功能。

最终现场：[20261130_033421_24e88742dc](20261130_033421_24e88742dc/verified.json)。Windows 上既有 `stable` 的真实版本为 Rust **1.99.0 b940084d7**；使用已安装 GNU 目标和 Zig 0.16.0 生成 x86_64 Linux ELF。既有 Ubuntu 24.04 镜像 ID 为 `sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b`，不拉取镜像或安装工具。依赖锁未修改，额外 Unix 依赖来自现有锁，构建使用 offline/locked。

实际结果：协议、传输、TM 共 29 个库/集成测试程序 **232 passed / 12 ignored**。启用 TLS 和 application_signals，包含真实 TCP/TLS、停止证明及 `current_exe` 子进程。

独立运行被忽略的信号目标：SIGINT、SIGTERM 各通过一次完整生命周期，各发送两次真实信号。PID 1 原 Commit 未返回时关闭准入，排空超时但连接和业务继续存活；重复信号后放行同一 Commit，最终 active=0、owner closed、peer EOF、退出码 0。普通测试中的 12 ignored 保留原标记；其中信号目标另外由控制器执行，其他需要原 Java/独立节点等环境的忽略目标不能当作通过。

[独立核验](20261130_033421_24e88742dc/audit/independent-validation.json)确认原文件摘要、构建产物清单、全部测试汇总和现场状态。五项重算 catalog 的证据反例全部拒绝：缺 SIGTERM、重复信号前进程死亡、信号类别错误、额外 Commit、删除 TLS 套件。

跨编译的 Windows `CARGO_MANIFEST_DIR` 由容器临时目录的同名符号链接映射到只读原源码，原始协议夹具保持不变。没有跳过路径相关测试或修改期望值。所有容器均已按本次所有权标签清理。

最终 catalog SHA-256：`3695a547d0ea600deb234515ee93e1a91b0517c6cd6ad62af86a02e2c1e06f9c`。

在已安装对应 GNU 目标、Zig 和现有镜像的 Windows 环境复现，开发目录限 D/E：

```powershell
python -B tools/application-signals/linux_container.py --zig <已有-zig.exe-绝对路径> --image sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b
python -B tools/application-signals/verify_linux.py docs/phase-2/evidence/linux-runtime/20261130_033421_24e88742dc
```

`--toolchain` 默认 stable，运行器记录实际 `rustc -Vv`，不把通道名当版本证据。[首轮探索现场](20261130_033322_4f69ddd8f6/verified.json)只有三个库 35 passed 及两项信号，仅保留探索历史，不用于证明最终 29 个程序或全部生产门禁。

这是 Docker Desktop Linux 内核与 Ubuntu 容器的组件运行，构建宿主仍是 Windows。Rust 1.85 Linux 目标尚未安装，未执行该版本 Linux 联试；也未证明本轮 MySQL/RM 崩溃恢复、原 Java TC 联合数据库事务、systemd/独立 Linux 主机、多发行版或生产长负载。完整 WP05/WP07 和 Phase 5–7 继续开放，既有 Windows 双版本全工作区结果不被本轮窄范围替代。
