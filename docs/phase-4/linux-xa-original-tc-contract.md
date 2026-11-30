# GNU XA 与 Linux 原 Java TC 联合验收

事实源为总架构 Phase 4 和 [MySQL XA 契约](../phase-2/mysql-xa-contract.md)。本增量补齐操作系统组合证据，生产 API、协议、迁移、默认特性及 AT 提交门禁保持不变。

Rust 1.99/1.85 的真实 GNU ELF，与固定原 Java TC JAR、固定 MySQL 在 Linux 容器运行。所有数据、日志、临时文件位于控制器独占 D/E 盘目录。客户端 UID 65532、只读根目录、零 capabilities、no-new-privileges；不声称具备生产网络隔离、TLS 或最小数据库权限。

1. 先用原 GNU 测试程序复现 Windows 专用证据路径断言；旧路径拒绝不得计为完整 XA 行为失败。仅扩充测试夹具的 Linux 专属挂载路径，保留 Windows D/E 限制。
2. 正式测试通过独立文件屏障暂停真实原分支 Prepare。控制器读取原 XA RECOVER 三分量、业务不可见、014 原身份、原 TC XA 登记、零 AT 锁，禁止由客户端摘要替代独立 SQL。
3. 仅解除该屏障，由原 TM 发一次 Commit/Rollback；原 TC 原回调驱动正式 XA 适配器完成。核对业务、014/015/016/017/018、Prepared 清理、原 TC 终态回复及文件日志 Completed，且原生 START/END/PREPARE/结束各一次、无 PhaseOne_Done。
4. 四个组合分别封存原 V1 帧、实际 ELF/编译器/进程及容器镜像/挂载/内核 PID、独立 SQL、general_log 和源输入；重算摘要后削弱证据须被拒绝。

本轮只有正常提交/回滚，不代替 Linux 进程或数据库崩溃、回包丢失、TLS、权限、生产部署及完整 Phase 4/后续阶段。原持久记录和 Java Undo 均不改变。
