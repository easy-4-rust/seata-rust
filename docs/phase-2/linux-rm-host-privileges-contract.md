# Linux 隔离宿主与分离数据库权限联合验收

延续既有分离授权、权限健康与 Linux 隔离契约；使用同一 deploy/mysql 模板和锁定元数据定义者，不创建第二套授权事实源。

双 Rust 1.99/1.85 的 Linux rbatis 写入器使用 host_tls_writer，正常宿主使用 host_tls_one/two；账号实际 X509/TLS 1.3、逐表/逐列授权，禁止 ALL/PROCESS、永久 DDL、Undo 改写、历史删除及宿主摘要/见证修改。正常宿主同时满足 UID 65532、零 capabilities、只读根/配置/证书及可写日志的既有 OS 隔离契约。控制器和测试管理员保持独立，不冒充受限运行身份。

每个账号先实际 TLS 登录并读绑定，再逐项执行既有权限拒绝探针。SHOW GRANTS、元数据定义者锁定与过程、原生 CRUD/隐藏约束拒绝必须有实际记录。原宽权限身份的无害绑定写探针应成功，以证明新拒绝来自权限变化。

提交/回滚两方向均保留 Pending 强杀、改写 Undo 拒绝和原字节恢复。恢复原字节前撤销次宿主 undo_log DELETE；原字节恢复后，必须观察同内核 PID 的原 TC 回调再次失败、MySQL 1142、权限 readiness 503/liveness 200，业务仍为阶段一值、原 Undo/SHA 与控制终态不推进、Pending 保留。重新授予同一权限后，同进程同分支完成、readiness 恢复 200、SIGTERM 0。

不改变生产实现、Java Undo、协议或默认实验提交门槛。全部写入器封闭、独立主机/systemd、容量/长负载、完整证书生命周期、完整 WP05–07/Phase 5–7 继续开放。开发与私钥仅 D/E。
