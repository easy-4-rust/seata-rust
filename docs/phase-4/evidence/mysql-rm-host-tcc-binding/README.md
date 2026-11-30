# TCC 宿主部署检查现场

当前合格包为 [20261130_222703_5f8cc301](20261130_222703_5f8cc301/result.json)。Windows Rust 1.99/1.85 的真实 MySQL 测试各执行两项，完整 SQL 以 HEX 记录，探测会话合计 62 个。

- 静态动作不要求 020，报告动作缺 020 时拒绝。Fence/上下文多余列、错误默认值、非事务引擎及触发器六种改写按范围拒绝，恢复后检查通过。
- 两版各一次真正的元数据锁等待取消、一次整体操作超时。失败连接在数据源关闭及再次取连接之前退出服务端，随后新检查通过。
- 独立 SQL 核验所有原探测会话 BEGIN、ROLLBACK、退出，无业务 DML、COMMIT 或原生 XA；最终 Fence、上下文及业务行均为零。十四项语义破坏被拒绝。

```powershell
python -B tools/formal-source-junit/verify_tcc_binding.py docs/phase-4/evidence/mysql-rm-host-tcc-binding/20261130_222703_5f8cc301
```

验证器核对源码归档、当前输入、保留在 E 盘的实际 PE 二进制及原运行结果。早期两包保留开发过程，不替代当前包。数据目录保留在专属 E 盘工作目录，自有 MySQL 容器已停止、删除并独立复查不存在。

这只证明部署绑定探测，不证明 TCC 业务权限、全部业务动作、TLS 或完整宿主门禁；宿主原 TC 与接管验证另见[运行现场](../mysql-rm-host-tcc-runtime/README.md)。
