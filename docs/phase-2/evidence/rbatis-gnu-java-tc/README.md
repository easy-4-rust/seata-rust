# rbatis GNU 客户端与原 Java TC 联试

对应[联合验收契约](../../rbatis-gnu-java-tc-contract.md)，运行器源码提交 `7af66be52`。业务实现、默认 COMMIT 和依赖保持原状态。这里的 GNU 指 Rust 客户端；固定原 Java TC 在 Windows 运行，不声称 Java TC 在 Linux 运行。

## 实际结果

| 证据 | 结果 |
|---|---|
| `20261130_124218_c6feb39b` | Rust 1.99/1.85 GNU ELF 各完成分类测试、严格 Clippy、INSERT/UPDATE/DELETE 的原 TC Commit/Rollback，共十二笔全局事务；四十八次 HTML/Python/派生 COUNT 模板调用、十二次原生分页调用。 |
| `../rbatis-derived-pagination/20261130_124453_9f5bfd0c` | 改写后运行器的 Windows 回归：相同十二笔事务、四十八次模板及十二次原生分页调用；两版分类与严格 Clippy 通过。 |
| `audit/evidence-controls.json` | 原包及搬迁基线通过，九项重算目录摘要后的证据篡改均拒绝；末次原包仍通过。 |
| `audit/validation.json` | 两个原包再次独立验证通过，共二十四笔全局事务；核对各自摘要，四个 GNU 子进程身份及全部自有容器清理。全计划仍未完成。 |

原独立验证器继续核对原 Java Undo parser、精确类型/行值、同事务持久 SHA、原资源和分支、精确锁、线缆帧次数、TC 回调及最终业务/恢复行。GNU 附加核对 ELF 编译器标记、真实内核 PID、固定镜像、MySQL 网络命名空间、二进制只读挂载、见证目录、只读根文件系统、资源预算和实际测试入口；不能用 Windows 结果替代。

九项证据反例为：Windows 入口、错误镜像、无内核 PID、可写根目录、错误网络、替换二进制挂载、跳过派生模板、错误事务方向、未清理容器。反例保留在 E 盘自有 scratch 目录；发布包记录变更现场、拒绝原因和重放脚本。工具测试十项通过，覆盖全计划清单的完整性。本轮没有重跑完整 Cargo workspace；受影响的是联试运行器，产品源码未改动。

## 重放

在仓库根目录运行：

```powershell
python -B tools/formal-source-junit/native_rbatis_mysql.py --derived-pages --gnu
python -B tools/formal-source-junit/native_rbatis_mysql.py --derived-pages
python -B tools/formal-source-junit/validate_rbatis_mysql.py docs/phase-2/evidence/rbatis-gnu-java-tc/20261130_124218_c6feb39b --full
python -B tools/formal-source-junit/validate_rbatis_mysql.py docs/phase-2/evidence/rbatis-derived-pagination/20261130_124453_9f5bfd0c --full
python -B tools/formal-source-junit/rbatis_gnu_evidence_controls.py docs/phase-2/evidence/rbatis-gnu-java-tc/20261130_124218_c6feb39b E:/codex-builds/rbatis-gnu-controls-new
```

前两条会生成新的自有现场，后续应对新目录执行验证。验证器要求工作源码与被测源码快照一致，源发生变化后应重新验收；反例 scratch 必须使用不存在的新目录。数据库数据及 GNU ELF 在 E 盘原工作目录保留；容器删除前核对 owner 和镜像，审计另用 `docker ps -a` 确认两个本次 owner 均无残留。

## 保留门禁

此轮补齐选定 rbatis 分页路径的 GNU 客户端／原 TC 联合证据。完整 ORM/插件、完整 GNU 故障与长期负载、全部写入器封闭、生产凭据及证书运维、完整 WP05/WP07 与 Phase 0–7 继续开放。既有依赖审计结论保持，未修复或忽略新的依赖风险，不发布生产准入结论。
