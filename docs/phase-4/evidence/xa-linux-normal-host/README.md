# 正常 MySQL RM 宿主 XA 验证

对应 [宿主 XA 契约](../../mysql-rm-host-xa-contract.md)及 [机器清单](../../mysql-rm-host-xa.json)。新增显式 `transaction_mode: xa` 与宿主 `xa` feature，正常宿主直接构造原 MySqlXaResourceManager；省略模式继续使用 AT。配置示例和运行边界见 [XA 部署指南](../../../../examples/mysql_rm_host/README_XA.md)。

## 实际运行证据

- `20261130_175442_94a47c41`：Rust 1.99/1.85 GNU ELF、原版 Java TC、实际 MySQL，共八笔 XA 全局事务。每版均覆盖正常提交/回滚及宿主 Pending 后 SIGKILL、同日志替换进程接管的提交/回滚。生产者先关闭 RM，回调由正常宿主处理；核对原帧、资源身份、原生命令次数、CRC 日志、五张协议表和业务物理终态。
- 每版两项实际数据库绑定测试：五表分别改结构及移走的十次拒绝，detached prepare/持久性两次拒绝，修复后恢复；另有两次独立观察到真实元数据锁等待后的任务取消。独立 MySQL 日志关联两个不同连接、ROLLBACK 及第三连接恢复，独立观察者确认测试用户会话归零。每版共二十八个绑定检查连接，没有写表、原生 XA 或 COMMIT。
- 同 PID 就绪检查实际经历 200 → 五表结构损坏后 503 → 原结构恢复后 200；检查认证探针、隔离参数、挂载及模式适用指标。
- [默认 AT 回归](../../../phase-2/evidence/mysql-rm-host-recovery/20261130_175732_03a42365)：Windows 双版本、双方向四笔。原正常宿主退出后改写 Undo 被拒绝，恢复原字节后同一分支完成。没有放开默认有变化 COMMIT。
- 三组重算摘要后的语义削弱共四十四项拒绝：宿主十八、通用十四、连接关联及类型化结束十二，报告在 `audit/*-controls.json`。

双版本默认工作区各 942 个普通测试和 9 个文档测试通过，282 项 ignored；宿主 XA 各 18 passed / 3 ignored。双平台相关严格检查通过。工作区结果早于最终测试夹具补齐 PROCESS 权限；最终 GNU 严格检查及真实数据库运行覆盖补齐后的测试源码。类型化结束格式测试另有双版本各两项。原始命令日志见 `audit/`。

## 失败与边界

`20261130_174152_cb8abc09` 是取消验证加入前的早期八笔现场，保留但不叠加到合格事务数。`20261130_175113_85dcf2fd` 保留首次取消测试失败：独立测试用户缺少元数据校验所需 PROCESS 权限。只修正测试授权，没有削弱生产结构检查。

原 Java TC JAR 没有改写，也没有加载调度重试 overlay。本现场不包含共享数据库故障，因此不关闭已复现的原 TC 调度停排门禁。完整 XA TLS、最小授权、长期负载、TCC 宿主业务注入、完整 Phase 4、WP05/WP07 及后续计划继续开放。

各运行包的 catalog 和冻结源码保持原字节。`audit/` 是运行后补充材料，包含独立复核日志、反例报告和自有容器清理复查；不伪装成运行前输入。二十四个 XA 自有容器已清理；AT 回归的已停止容器单独核对 owner、镜像、数据绑定后删除，保留数据目录；四个 owner 的容器清单均为空。

## 复核命令

在仓库根目录执行：

```powershell
python -B tools/formal-source-junit/validate_linux_xa_original_tc.py docs/phase-4/evidence/xa-linux-normal-host/20261130_175442_94a47c41
python -B tools/formal-source-junit/validate_xa_binding_retirement.py docs/phase-4/evidence/xa-linux-normal-host/20261130_175442_94a47c41
```
