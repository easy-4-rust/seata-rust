# GNU / Linux 原 TC XA 验收

对应[Phase 4 增量契约](../../linux-xa-original-tc-contract.md)及[机器记录](../../linux-xa-original-tc.json)。生产 Rust、公共 API、迁移与默认特性均未改。本轮只扩充测试夹具的专属 Linux 挂载路径，并在真实 Prepare 后增加由外部独立 SQL 释放的测试屏障；原 Windows D/E 限制和无屏障路径保持。

| 最终实际证据 | 结果 |
|---|---|
| `20261130_145506_a8dc8444` | 旧 GNU 程序真实运行，在 Windows 专用输出路径断言处失败。此 RED 不计为 XA 业务引擎缺陷或成功事务。 |
| `20261130_150709_c27648cc` | Rust 1.99/1.85 的真实 GNU ELF、Linux 原 Java TC、MySQL 完成提交/回滚四笔全局事务。独立观察原 Prepared 三分量、未提交业务不可见、原 TC XA 登记和零 AT 锁；终态同时核对原 V1 登记/回调/全局响应、业务与 014–018 五表、真实 general_log 及带 CRC 的原 Pending/Completed 日志。 |
| [Windows 对照](../xa-managed/java_20261130_145827_d1a39488) | 当前同一 Rust 源的两版 Windows 另四笔原 TC 提交/回滚通过原有验证器。该现场显式使用原有测试认证扩展；不计为 Linux 原 TC 原 JAR 四笔。 |
| `audit/evidence-controls.json` | 十四项重新计算 catalog 后的证据削弱全部拒绝，原包前后基线通过。覆盖范围、原 Prepared、业务可见性、TC 类型、见证、原生结束、回调、重算 CRC 的日志身份、TC 镜像/JAR 挂载、容器删除、实际 ELF 摘要、检查点和五表事实。 |
| `audit/native-*` / `green-*-clippy.*` | 双版本 XA 组件各 5 passed / 0 ignored；Windows MySQL XA 全目标严格检查、GNU live_xa_java 目标严格检查通过。完整工作区本轮未重跑，不能引用此前 949 项作为本轮新结果。 |

GNU 客户端实际 UID 65532、只读根、零 capabilities、no-new-privileges；二进制只读，唯一专用证据目录可写并绑定到自有 D/E 目录。TC 与 MySQL 的真实内核 PID、固定镜像、共享 Linux 网络命名空间、原 JAR/Connector-J 的只读挂载及无改写启动命令另由 `validate_linux_xa_environment.py` 事后独立核对。环境验证器和反例工具不是冒充运行前已存在的输入；其执行源码和结果在 audit 内单独封存。

## 诊断与重跑边界

`20261130_145742_9a89c74c` 是首轮四笔运行现场，验证器曾错误假定 TC 数据库 branch_type 为数字、可选长度为 -1，并假定只会有一个回调。实际原数据库保存字符串 XA，线上的类型是 3，可选空字段/原日志按长度零编码；原 TC 可以自然重试同一分支，必须按连接和请求号逐一关联原响应，同时仍要求原生结束命令仅一次。修正验证器后进行了完整重跑。

`20261130_150117_9b133674` 已通过当时验证器，但缺五表完整独立观察，最终再补齐原 schema/资源/空上下文/实例 UUID 绑定及五表前后事实并重跑，正式验收仅使用 `20261130_150709_c27648cc`。诊断中跳过已修改验证器自身来源核对的输出明确不作为验收；最终包无任何来源跳过。早期包、原输出和源 ZIP 保持原样，不把额外诊断事务叠加为最终通过数量。

## 重放

先用实际 GNU 交叉构建生成两版 `live_xa_java` Cargo JSON（`--features xa --no-run --message-format=json`），再执行：

```powershell
python -B tools/formal-source-junit/linux_xa_original_tc.py --build-199 ABSOLUTE_199_JSON --build-185 ABSOLUTE_185_JSON --work-root D:/codex-builds
python -B tools/formal-source-junit/validate_linux_xa_environment.py docs/phase-4/evidence/xa-linux/20261130_150709_c27648cc
python -B tools/formal-source-junit/linux_xa_evidence_controls.py docs/phase-4/evidence/xa-linux/20261130_150709_c27648cc E:/codex-builds/linux-xa-controls-new
```

实际构建脚本、编译 JSON、原输出、源 ZIP 和保留 ELF 摘要均已归档。所有自有容器按 owner/镜像核对后删除，审计再次确认无残留；D/E 的数据库、日志、旧 GNU 程序与诊断现场保留。两个正常方向不证明 Linux XA 的进程/数据库崩溃、回包丢失、TLS/权限、生产拓扑或完整 Phase 4。AT 公开有变化 COMMIT、完整 SQL/写入器、WP07 及 Phase 5–7 仍开放。
