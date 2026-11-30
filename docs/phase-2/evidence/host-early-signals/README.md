# 正常 RM 宿主首次等待前信号与双 Rust Linux 恢复

后续 [Windows 早到事件修复](../host-windows-signals/README.md)已补齐构造时 Ctrl-C/Ctrl-Break 注册。当前 Unix 回归为 [Rust 1.99](20261130_132921_1af92b86/result.json) 和 [Rust 1.85](20261130_132924_b4a7b276/result.json)：四项真实信号及取消后复用通过，执行 E 盘独立保留 ELF。该回归不含数据库或原 TC 事务；下文保留原 Unix 实施阶段的源码与统计，不能把当时“Windows 保留原实现”视为当前状态。

对应 [宿主契约](../../../phase-1/mysql-rm-host-contract.md)，延续 WP07 验收，不另建规格体系。唯一生产修改为 ProcessControl：Unix 构造时立即注册 SIGINT，和已有 SIGTERM 一样保存首次 wait 前送达的事件。取消一次 wait 后仍可继续等待。Windows 保留原实现；协议、Java Undo、SQL、依赖锁及默认实验提交门槛未改。

旧实现将 ctrl_c Future 装箱，但首次轮询前尚未注册 SIGINT。真实 Linux PID 1 在 ready 后、首次轮询前接收信号：[旧版现场](20261130_045650_a0bcf338/result.json) SIGINT 超时退出 101，SIGTERM 对照退出 0。修复后 [Rust 1.99](20261130_051513_7f33b6b9/result.json) 与 [Rust 1.85](20261130_051513_c3761822/result.json) 的 SIGINT/SIGTERM 四项均退出 0；每项另取消一次 wait 后接收第二个真实信号。没有把早期中间通过现场重复计数。

[独立核验](audit/independent-validation.json)校验真实镜像、PID 1、送达早于 poll 的时间顺序、容器身份、退出状态、当前源码及实际 ELF 的编译器标记。[六项反例](audit/negative-controls.json)在独立 D 盘副本重算 catalog 后仍被拒绝：送达晚于轮询、ready 已轮询、取消后不可复用、编译器误标、容器身份变化、非零退出。这些是证据校验反例，不替代真实 OS 用例。

Windows 双 Rust 宿主目标各 8 passed / 0 ignored，严格 Clippy 通过；GNU Linux 宿主所有目标严格 Clippy 两版通过。检查日志保留在 windows-checks-20261130，早期目标缺失及测试 expect lint 失败也原样保留。最终测试已去除 expect，未通过放宽 lint 规避。

另完成当前生产修复的 [Linux mTLS/数据库 TLS 双版本组合](../linux-tc-mtls/README.md)：两版各两笔原 Java TC 全局提交/回滚，共四笔；原 Pending 强杀恢复、改写 Undo 拒绝、恢复原字节同分支成功、续期身份与 SIGTERM 清理通过。Windows transport 各 9 passed / 5 ignored 与严格检查仅执行一次，联合现场以 shared-windows-checks.json 标明复用。不宣称重新执行全工作区。

Rust 1.85 GNU 标准库作为隔离构建输入保存在 E 盘，34 个文件摘要、官方 manifest 与来源记录在 audit。未运行 rustup 安装、组件安装脚本或修改已安装编译器；目标 RUSTFLAGS 显式指定隔离 sysroot，host 工具继续使用原 MSVC 标准库。[官方交叉编译说明](https://rust-lang.github.io/rustup/cross-compilation.html)、[Cargo target rustflags](https://doc.rust-lang.org/cargo/reference/config.html#buildrustflags)、[固定 1.85 manifest](https://static.rust-lang.org/dist/channel-rust-1.85.0.toml)。压缩包及库文件不进入 Git，使用 gnu185_sysroot.py 按固定 SHA-256 复验/准备。

复验命令（仓库根目录）：

```powershell
python -B tools/application-signals/verify_host_early.py docs/phase-2/evidence/host-early-signals/20261130_051513_7f33b6b9 docs/phase-2/evidence/host-early-signals/20261130_051513_c3761822 docs/phase-2/evidence/host-early-signals/20261130_045650_a0bcf338 docs/phase-2/evidence/host-early-signals/windows-checks-20261130
```

所有写入位于 D/E。上述四项信号和四笔联合事务只关闭对应选定场景；侧车生产发布、证书撤销全生命周期、Linux 最小权限完整组合、systemd/独立主机、长期负载和全部 WP07/Phase 5–7 继续开放。
