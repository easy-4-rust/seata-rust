# 原版 TC 2.5.0 GNU TCC 宿主恢复验收

延续 `tc-250-tcc-recovery-contract.md` 的两个真实业务动作、原注册身份和动态上下文语义，补齐 Linux GNU 平台证据。规格事实源仍为本仓库现有 Phase 4 验收契约。

覆盖 Rust 1.99.0 / 1.85.0 × delayed / immediate 上报 × commit / rollback，共 8 个真实全局事务、16 个分支。使用原版 TC 2.5.0、原 MySQL、独立 Try 生产者和正式 `MySqlRmHost::start_tcc`，不得替换回调或重造注册回执。

```mermaid
sequenceDiagram
    participant P as GNU Try 生产者
    participant T as 原版 TC 2.5.0
    participant H as GNU TCC 宿主
    participant D as MySQL
    P->>D: 两个 Try 和上下文持久化
    P->>T: 原始注册及策略对应的上下文上报
    P->>P: 关闭生产者 RM
    H->>T: 正式注册并接管
    P->>T: 一次原始 End
    T->>H: 原分支回调
    H->>D: Pending 后阻塞于真实业务行锁
    Note over H: SIGKILL 137，非 OOM
    H->>H: 独立正式 FileBranchStore 重开 Pending 副本
    H->>T: 第二宿主重新注册
    T->>H: 重试同一分支
    H->>D: 释放行锁后完成一次终态写入
    H->>H: 干净关闭，正式重开 Completed 副本
```

必须保存原始线包、容器实际 inspect / wait / logs、MySQL performance_schema 行锁等待及旧连接消亡、原日志 CRC 和身份、正式重开输出、Fence / 上下文校验和 / 实际 DML / 认证指标。容器使用已固定镜像、非 root、只读根、cap-drop ALL 和 no-new-privileges；宿主及生产者运行于同一 MySQL 网络空间，二者容器身份各自独立。两代宿主的 Linux 内 PID 都可为 1，必须依据不同容器 ID、真实内核 PID 和运行时间辨别，不能误用 Windows PID 映射。

上报策略保留：delayed 仅最终上报，immediate 两次上报；最终业务提交为 `(1,14),(2,18)`，回滚为空。Fence 原始身份、动态上下文 revision 和 checksum 必须与真实注册及上报匹配。End 的未知结果必须保留，不得伪造成功响应。

实际运行证据和独立语义校验、完整重编目录后的反例、双工具链静态检查均通过前，不得宣称本项完成。本项不证明 GNU XA、TLS / mTLS / 凭据轮换组合，也不证明全计划完成。
