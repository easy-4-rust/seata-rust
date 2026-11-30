# 宿主部署前静态检查验收

对应契约：[MySQL RM host](../../../phase-1/mysql-rm-host-contract.md#部署前静态检查)。本轮为既有 V1 宿主增量，不改变 V1/TC 实施顺序或生产门禁。

- `--check-config` 复用正常 `HostConfig::load`；成功只报告静态配置有效，先于运行时、停止控制、进程日志及宿主启动退出。绝对配置路径、固定脱敏诊断和 64/78 退出码保持一致；与 stdin 停止选择互斥。
- [RED](20261130/red.stdout)：旧实现拒绝新标志，两个目标行为测试因得到 64 而失败；重复/冲突用法测试通过。最终四项真实进程测试覆盖成功、缺凭据/配置错误、数据库 TLS 身份不成对/CA 不可读、TC DER 实际解析拒绝、重复/冲突参数。
- Windows Rust 1.99/1.85 的完整宿主包测试各 15 passed / 3 ignored；四组 Windows/GNU 全目标严格 Clippy 通过。ignored 的外部数据库/信号控制场景本轮没有重跑，不能计为通过。
- [GNU 运行记录](20261130/gnu-runs.json)：两版各 4 passed / 0 ignored。固定 Ubuntu 镜像、无外网、UID 65532、只读根目录、无 capabilities、no-new-privileges；实际 ELF 的路径/SHA 及构建 JSON 保留。测试目录仅绑定 E 盘自有目录。容器采用 --rm，自有测试目录及产物保留。
- 成功和静态失败均核对独立 DB/TC/指标监听器无连接、目录条目/既有分支日志字节不变；配置启用进程日志及轮转，仍没有创建文件。输出不含路径、身份或凭据值。

本轮没有运行远端 MySQL/TC 事务、证书握手或完整 Rust 工作区。静态成功不证明日志独占/可写、远端认证/权限/迁移、恢复完成或 readiness；原正常启动和线上健康验收仍必需。默认 COMMIT 与 Undo/SHA 存储格式未变，完整 WP05–07/生产写入器及后续计划继续开放。

`20261130/source` 为已测试源码；`manifest.json` 校验材料字节，不单独证明行为。`qualification-controller.py` 为本机复现控制器（使用保留的 D 盘构建日志及 E 盘产物）；测试语义由当前正式 `check_config.rs`、实际 stdout/stderr 和构建输出共同界定。原始日志不包含部署密钥。
