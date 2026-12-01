# 固定 Java TC 版本兼容矩阵

对应 [2.5.0 运行契约](../../tc-250-runtime-matrix-contract.md) 与 WP07。原始 Java TC **2.5.0 的 Windows 正常事务基线**已通过独立核验；正常宿主恢复、GNU、安全组合和完整版本矩阵继续开放。

| Windows Rust | AT / 原生 rbatis CRUD | TCC | XA | 全局事务 / 分支 |
|---|---:|---:|---:|---:|
| 1.99 | 6 | 2 | 2 | 10 / 10 |
| 1.85 | 6 | 2 | 2 | 10 / 10 |

每种模式均包含 commit/rollback。AT 每方向使用统一客户端执行三个原生 rbatis 实体操作，显式启用现有 `experimental_changed_commit` 验收特性；业务值、全局锁、同事务 Undo/SHA 和原持久终态逐笔核对。TCC 核对原动作上下文、同库 Fence/业务；XA 核对实际 START/END/PREPARE/COMMIT 或 ROLLBACK、原身份、持久控制和空未决集合。20 个分支的日志均为原身份 Pending→Completed。

[实际运行包](runtime-20261201_085326_e88c6743/result.json)、[独立汇总](audit-runtime-20261201_085326_e88c6743/independent-validation.json)和[反例证明](audit-runtime-20261201_085326_e88c6743/counterexamples.json)保留 12 个运行组、20 笔全局事务、676 条原生帧和 24 份成功标识响应；响应中的服务器版本均为原始 `2.5.0`。29 项完整反例在实际重算目录摘要后被拒绝，并从保留的字节差分重新复验，覆盖每个运行组的回调身份、实际版本、入口/依赖挂载、Undo/SHA、物理终态、原生 XA PREPARE 和有效 CRC 的未完成日志。

12 份 AT Undo 通过原始 Java 2.5.0 parser 的读取和语义重编码。额外三个客户端 JAR 仅用于独立 Java oracle；源码包共 219 个 Java 文件与固定官方源包逐字节一致，Maven Central 校验响应和固定 SHA-256 随[依赖证明](audit-runtime-20261201_085326_e88c6743/java-client-dependencies.json)保留。服务器仍只读挂载原始分发包的 223 个文件、212 个依赖 JAR及固定驱动，使用原始旧版 PropertiesLauncher，无 overlay。发布审计以精确小数解析复核重编码结果，保留大整数、小数末位、SQL 类型和字节数组语义。

两版三个实际客户端测试目标的严格 Clippy 检查通过，9 项 Python 检查器测试通过；897 个生产 Rust/Cargo 文件保持原字节。本轮未重跑完整工作区。完整 owner 标签查询确认两个自有容器已移除。首轮[夹具失败现场](runtime-20261201_085045_6ca52059/failure.json)保留：缺少既有自增步长 7/偏移 3 导致生成键 100/101 不一致，在分支登记前失败；修正夹具后完成本次运行，失败尝试不计入 20 笔通过。原始运行包仍保留执行时“等待独立验证”的阶段字段，最终状态以独立汇总为准。

发布包复验（`--controls` 会实际还原并重验全部 29 项反例）：

```powershell
python -B tools/formal-source-junit/verify_tc250_publication.py docs/phase-4/evidence/tc-version-matrix/audit-runtime-20261201_085326_e88c6743 --controls
```

夹具使用 root 数据库账号和显式回环明文；本轮仅关闭上述 Windows 正常路径增量。2.5.0 恢复、GNU、TLS/权限/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁和 Phase5–7 保持开放。

# 原始 2.5.0 发布物准备记录

以下保留准备阶段的独立记录。准备包只包含原始发布物固定，其新增运行事务数为 **0**；后续实际事务记录在上方的新运行包中。

来源为 [Apache 2.5.0 官方归档](https://archive.apache.org/dist/incubator/seata/2.5.0/)与[官方发布标签](https://github.com/apache/incubator-seata/releases/tag/v2.5.0)。标签对象固定为 `e8a402b6d77196581713d2df49524073b3ef0cfe`，提交为 `989db47c77fcfdc60879821962be619ecbe6b70a`，根树为 `28033ea3b5697dddb4e8e98b127830d938fa4af3`。

- 源包与二进制包均核对固定的官方 SHA-512，归档保存在独立 D 盘目录。
- 重算全部 2121 个 Git 目录对象；源包的 3575 个文件与固定提交的 Git blob 全量一致，无缺失、额外文件或差异。
- 按原字节暂存服务端 223 个文件，包含 212 个依赖 JAR；原始 Manifest 和旧版 `org.springframework.boot.loader.PropertiesLauncher` 保持。分发包没有 MySQL JDBC 驱动，接入时须显式绑定已有固定驱动及其摘要。
- 九项完整反例重新生成目录摘要后均被拒绝，包括改写固定摘要、Git blob 映射、缺失源码、虚报事务/签名验收、改写 Manifest、错误入口、遗漏 JAR，以及实际改写暂存服务端 JAR。原始发布物不受反例修改。

[原始准备包](preparation-20261201/preparation.json)、[源文件对照](preparation-20261201/source-git-comparison.json)、[运行文件清单](preparation-20261201/runtime-profile.json)与[独立验收](audit-preparation-20261201/independent-validation.json)分别保存发布物、Git、文件和检查器证据。标签对象未签名，GitHub 提交元数据报告提交验证通过；本次未执行本地签名验证或可重现构建。

复验：

```powershell
python -B tools/formal-source-junit/audit_tc_250_preparation.py docs/phase-4/evidence/tc-version-matrix/audit-preparation-20261201 --recheck-controls
```

正常提交/补偿现已有上述 Windows 双版本现场。2.5.0 的正常宿主恢复、GNU 与安全组合，以及与既有 `cba73e1` 原 TC 现场的完整组合验收继续推进。该准备项及本次正常基线均不关闭完整版本兼容性、WP07、生产门禁或其余全计划。
