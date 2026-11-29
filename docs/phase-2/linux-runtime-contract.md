# Linux 组件运行与真实信号验收契约

对应现有架构计划及 V1 清单 WP07 的 Linux、停机与排空要求。本增量沿用已交付的 `ApplicationSignals` 和原生 TM，不修改公共接口或扩大首期事务范围。

验收必须执行 Linux ELF，不能用 Windows 通过或交叉编译成功代替运行。运行器只使用已安装 GNU 标准库目标、Zig 和已有不可变 Ubuntu 镜像，不安装工具或拉取镜像；产物与缓存只写 D/E。记录编译器真实版本，不能以 `stable` 名称推断版本。

对 SIGINT、SIGTERM 各启动一个独立、带本次所有权标签的 Linux 容器。Rust 测试作为 PID 1，先建立真实 TCP TM 组件对端，原 Commit 响应保持未返回。外部控制器核验活跃事务后发送真实信号，证明关闭准入、排空超时、原事务及连接继续存活。第二次同类信号必须在原 Commit 放行前送达，随后同一请求完成、活跃数归零、所有者关闭且对端收到 EOF。容器退出码和测试日志必须通过。

另执行 Linux 协议、传输与 TM 的库及集成测试，启用 TLS 和 application_signals，保留通过/忽略数量。跨编译时 `CARGO_MANIFEST_DIR` 包含 Windows 路径，运行器在容器临时目录建立指向只读源码的同名符号链接，使原测试读取原始协议夹具，不修改源码、测试或期望值。保留构建 JSON、ELF SHA-256、镜像 ID、内核、信号前 PID/挂载/运行状态、原始阶段文件、源码输入摘要和文件目录摘要。

边界：这是 Windows 工具链生成 GNU ELF、Docker Desktop Linux 内核运行的组件验收。TCP 对端是组件夹具，不是原 Java TC；不证明 MySQL/RM 恢复、systemd、独立 Linux 主机、完整发行版矩阵或生产长负载。未实际执行的 Rust 1.85 Linux 项继续开放，不能关闭 WP07 或 Phase 5–7。
