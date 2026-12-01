# 独立 TC 宿主运行说明

本入口将既有存储、mTLS 请求服务及持久恢复调度接为一个真实进程。对应[宿主契约](tc-host-contract.md)，不等于全部独立 TC/Phase 7 CLI 或完整生产部署验收。

## 配置与构建

在仓库根目录执行：

```powershell
cargo +stable build --locked --offline -p seata-server --features tls --bin seata-server
```

`+stable` 在本次环境为 Rust 1.99，Rust 1.85 使用 `+1.85.0`。没有默认工具链漂移保证；发布应固定实际工具链及制品摘要。二进制位于配置的 Cargo target 目录；Windows 名称为 `seata-server.exe`。

复制[配置示例](tc-host.example.json)到自有 D/E 盘部署目录，修改发布地址、数据库、应用和精确资源身份，准备其引用的文件。示例仅是模板，未包含真实证书或秘密，不能直接作为已通过的运行配置。

所有相对材料路径均以配置文件所在目录解析。JSON 最多 256 KiB，未知/重复字段拒绝。数据库密码与共享秘密模式的注册秘密使用单行 UTF-8 文件，去除一个结尾 LF/CRLF，不裁剪其他空格。数据库密码最多 4096 字节，应用秘密 16–1024 字节；文件访问权限由部署者管理。TC 根、链和私钥使用 DER，MySQL CA 使用 PEM。check 对本地 TC TLS 材料执行构造校验；MySQL CA/主机的实际验证发生在数据库连接时。

数据库默认要求 VerifyIdentity；`allow_loopback_plaintext=true` 只允许数字回环地址且不能同时指定 CA，仅用于显式本机验收，不自动回退。TC 入站始终为 mTLS。共享秘密模式仍需原角色、应用、组、秘密及资源授权；新增[显式叶证书模式](tc-certificate-auth-guide.md)按同一 mTLS 叶证书指纹和显式身份范围授权。CA/SAN 不自动映射应用身份。

帧预算 1 KiB–1 MiB，pending 每连接 1–1024，连接数/请求数沿用原服务上限；连接数 × pending × frame 的载荷乘积最多 256 MiB。这是配置准入估计，不是整个进程的 RSS 上限。数据库池 2–64，后台并发不得大于池容量；恢复保护还有独立物理连接，部署容量须计入入站恢复和调度并发。I/O 和排空期限各 1–60000 ms。

## 显式初始化和运行

配置准备后，使用实际二进制路径执行：

```powershell
& 'E:/seata-tc/seata-server.exe' check 'E:/seata-tc/config.json'
& 'E:/seata-tc/seata-server.exe' migrate-fresh 'E:/seata-tc/config.json'
& 'E:/seata-tc/seata-server.exe' run 'E:/seata-tc/config.json'
```

上述部署路径是示例，需替换成真实制品位置。check 只读本地材料，不连接数据库或启动监听。migrate-fresh 要求独占的全空数据库；使用专属连接与数据库级命名锁顺序执行 001–004，然后写入宿主版本及迁移指纹。MySQL DDL 不可事务回滚，部分失败会保留现场；重复或非空初始化一律拒绝，不清表、不重置编号。初始化账号与运行账号可以使用不同配置文件；生产窄授权矩阵尚未联合验收。

run 不执行 DDL。它要求宿主版本/指纹匹配、自有十张表为 InnoDB、序列有效，绑定显式确定的地址，再同时启动监听与后台调度。原先仅手动安装 001–004 的库不会被自动接管；历史编号边界、锁和任务升级仍需专门方案。版本指纹用于识别迁移来源，不证明数据库管理员未改动列定义或业务数据。

ready 输出包含实际地址和进程 PID，仅证明版本准入及监听已建立，不是端到端业务健康保证。后台任务失败会停止同级任务并失败退出；不会因丢失调度表而自行重建。正常停止排空，超过期限则取消任务并返回失败；进程退出不证明在途业务失败。

Windows 接入 Ctrl-C/Ctrl-Break，Unix 接入 SIGINT/SIGTERM；首轮在 Windows 使用显式 stdin 控制；后续[GNU Linux 现场](README.md#gnu-linux-宿主与强杀恢复增量)已实际验证子进程及容器 PID 1 的 SIGINT/SIGTERM，并验证单 TC SIGKILL 后原分支恢复。固定 Ubuntu 容器验收仍不等于生产远程发布或长期负载验收。需要管道控制时显式增加 `--stdin-shutdown`，输入 `shutdown` 加换行或关闭 stdin；非法/过长控制输入仍先停止资源，再失败退出。读取线程不是 Tokio 阻塞任务，不阻碍运行时退出。

stdout 使用版本化 JSON 事件 `configuration_validated`、`schema_initialized`、`ready`、`stopped`、`error`。只有成功排空才输出 stopped 并成功退出，错误只含静态分类，不回显配置路径、SQLx 原错误、秘密或证书。跨应用授权不以日志内容为依据。

远程生产发布、更多 Linux 环境/信号故障、MySQL TLS/窄授权、证书生命周期、Java/Go 互操作、完整协议/模式、旧库升级及进程强杀后的完整恢复仍保持独立门禁。
