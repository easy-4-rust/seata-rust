# 正常宿主 Windows 早到停止事件

沿用 WP07、[宿主契约](mysql-rm-host-contract.md)与[启动清理契约](mysql-rm-host-startup-control-contract.md)，补齐 ProcessControl 在 Windows 的事件注册时机。原 Unix 接收器、显式 stdin、启动控制器及事务生命周期保持。

1. 在启用 signal 驱动的 Tokio 运行时内，ProcessControl::new 返回前同步安装 Windows Ctrl-C 和 Ctrl-Break 接收器。不能仅保存一个尚未轮询的 ctrl_c Future，让配置加载和首次 wait 之前的事件丢失或触发系统默认退出。
2. 早于首次 wait 的事件必须由原接收器保留；取消一次等待后，同一 ProcessControl 仍可接收后续事件。两个接收器都属于原控制对象，不在等待失败或取消后重新安装。
3. 注册失败或信号流意外关闭保留静态 signal_setup/signal_wait 错误，由原拥有者执行清理；收到信号本身不等于清理完成。事件可按底层 OS/Tokio 规则合并，不承诺每个重复事件单独交付，不将第二次事件解释为强杀。
4. Windows 服务控制管理器、关机/注销事件及无限阻塞 I/O 抢占不在该接收器范围。默认 COMMIT、协议、Undo/SHA、数据库迁移、业务重试规则保持。

先用旧实现及真实 Windows 控制台事件取得失败，再验证两版 Rust 的 Ctrl-C/Ctrl-Break 在 first wait 未轮询时已送达、取消等待后以另一种事件完成。控制器只能附着自有隐藏控制台，记录原 PID、内核进程状态、事件 API 的成功结果和时间顺序；不能把文件放行或伪造停止结果作为 OS 事件。Unix SIGINT/SIGTERM 原测试须回归。完整宿主/原 TC 负载与生产服务管理验收继续开放。
