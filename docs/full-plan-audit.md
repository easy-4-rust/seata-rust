# 全计划逐项核对入口

规格事实源继续为[架构与 Phase 0–7 路线](architecture/SEATA_RUST_ARCHITECTURE_PLAN.md)和[V1 WP-00–07 验收清单](phase-0/v1-implementation-acceptance-checklist.md)，各增量契约与 ADR 保留原效力。本文件和机器清单只服务交付核对，不替换规格，不创建新的规格体系。

## 当前核对结果

[机器清单](full-plan-audit.json)收录两个主规格的每个非空源行，包括正文、表格、清单、示例和图。每个区块保留文件、行号、章节、原文及摘要；同名条目不会合并。架构路线八个 Phase 中有 49 个路线条目，八个 WP 有 88 个验收项。总计 855 个文档区块不等于 855 个独立需求，也不能据此计算完成率。

| 工作包 | 验收清单条目数 | 文档未勾选数 |
|---|---:|---:|
| WP-00 | 12 | 1 |
| WP-01 | 9 | 0 |
| WP-02 | 12 | 0 |
| WP-03 | 12 | 0 |
| WP-04 | 10 | 0 |
| WP-05 | 14 | 12 |
| WP-06 | 10 | 0 |
| WP-07 | 9 | 9 |

全源清单另含 V1 Definition of Done、Phase 0 出口条件等条目：共 72 个已勾选和 35 个未勾选项，其余 748 个区块需人工判断其需求、设计、示例或说明性质。已勾选表示源文档声明，工具统一标记为 `declared_checked_not_revalidated`；本次没有重新执行其对应运行时证据。未勾选项标记为 `declared_open`。因此本清单的 `verified_requirements` 为零，`whole_plan_complete` 为 false。

## 复现及变更检测

在仓库根目录运行，不需要安装依赖：

```powershell
python -B -m unittest discover -s tools/delivery-audit -v
python -B tools/delivery-audit/audit.py --check
```

主规格发生变化后，先审查变更，再生成并提交更新清单：

```powershell
python -B tools/delivery-audit/audit.py
```

`--check` 对完整源文件摘要和生成结果逐字节比对；新增、删除、修改或换行变化都会使旧清单失效。缺失任意 Phase 或 WP 时生成直接失败，不会默默缩小范围。代码围栏中的复选框不计作验收项。十项测试覆盖来源变化、后续阶段丢失、工作包丢失、重复项、正文/表格/图保留及防止误报完成。

## 仍须完成的实际工作

下一轮应按源条目关联实现、原始运行结果、独立验证器和剩余条件，不能仅凭链接存在或测试总数关闭条目。现有[交付跟踪](delivery-progress.md)提供证据入口，但这些入口仍需按相应条目的完整范围核验。

- WP05：完整 SQL、镜像、锁、补偿及写入器准入，默认有变化 COMMIT 门禁继续保留。
- WP07：部署配置、凭据/证书运维、兼容矩阵、长期负载、安全与生产恢复验收。
- Phase 4：完整 XA/TCC 模式及其生产门禁。
- Phase 5：正式 Rust TC 的 Session Store、Lock Manager、Recovery Engine、Retry Scheduler、Timeout Manager 及三语言客户端兼容。
- Phase 6：集群、注册发现、配置中心、多存储、管理 API 和监控审计。
- Phase 7：Saga、PostgreSQL、更多 ORM/RPC、CLI、插件及完整 Java 能力对照。

以上没有删除 Phase 0–3 的未关闭条件；完整原文均保留在机器清单中。此轮只补齐范围核对与来源变更检测，没有新增数据库现场，也没有将任何全计划门禁标记完成。
