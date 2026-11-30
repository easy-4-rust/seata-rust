# SDK 显式宿主部署材料验收

后续[包内正常宿主原 TC 恢复联试](../sdk-host-runtime/README.md)已在两版 GNU 宿主完成四笔真实事务，并实际使用包内迁移、授权模板及配置原文。以下四套构建/CLI 的零数据库事务计数仍保留，不将后续运行混入本次原始统计。

对应[部署材料契约](../../sdk-host-deployment-contract.md)。导出器实现为 `40db7d1a5`，输出前源变更拒绝修复为 `11fb43c69`；本次 SDK 来源固定于完整提交 `11fb43c695ebc845b08f620cdcbbda2ce6553901`。运行器和独立核验器提交为 `f30ae4046`。

## 行为

`tools/export_sdk.py --with-host-deployment` 显式附带三个分离账号 SQL 模板、其原 README、原宿主/客户端配置示例和 `DEPLOYMENT.md`。原 workspace 中的宿主源码、迁移与六项根 patch 仍为原字节。新指南给出正常功能宿主的构建、X509/TC 身份分离、表权限/绑定、日志、就绪及原分支恢复边界，原文档链接固定到 SDK 来源提交。

默认包不声明部署配置、不加入部署材料。新模式只选择四个已跟踪部署文件，不扫描部署目录里的私钥或环境文件。缺材料、删除配置标记、重算摘要后的部分包、导出期间 HEAD 移动或所选文件变脏，均拒绝；源变动拒绝发生在输出目录创建前，不留下看似完整的新包。

## 实际验证

| 证据 | 结果 |
|---|---|
| `audit/red.stderr` | 旧工具缺少部署选项，四项新增测试实际失败。 |
| `audit/partial-red.stderr` | 初版结构验证未拒绝删除宿主 Cargo 清单的重算包；补齐必需源材料后拒绝。 |
| `audit/drift-red.stderr` | 旧流程未拒绝中途变脏/移动 HEAD；新增输出前复核后，两项回归通过。 |
| `audit/final-tests.stderr` | 全部 17 项打包测试通过，包含默认导出、原字节、固定材料、秘密目录不扫描、重复 ZIP、已有输出、链接/越界、搬迁、独立验证器及配置完整性。 |
| `20261130_134303_02d02a04` | 两次真实显式导出 ZIP 字节一致；默认包另行核验。整体解压搬迁后，Windows/GNU × Rust 1.99/1.85 四套正常宿主均实际构建并运行 `--help`；依赖图无实验提交功能。GNU CLI 在固定、无网络、只读容器中执行。 |
| `audit/independent.stdout` | 独立核对 SDK 全部源闭包、Git 原字节/树模式、ZIP/描述文件、宿主材料、默认包及四个搬迁构建/运行路径。Git archive 的 tar.umask 不代替 Git 树原模式。 |
| `audit/standalone.stdout` | 从搬迁包运行其自带 `verify_bundle.py`，核验成功；不依赖仓库工具的导入路径。 |
| `audit/validation.json` | 17 项测试与四个构建/CLI 配置通过；数据库事务、部署服务均为零。没有重跑完整 Rust workspace，也没有新增依赖。 |

源码 ZIP 和描述文件随证据归档；完整搬迁目录与四个不可变运行二进制保留在 E 盘自有工作目录。公开测试材料仍属于原 SDK 源码，不能作为部署证书/凭据使用。

## 使用与重放

从仓库根目录导出到不存在的新目录：

```powershell
python -B tools/export_sdk.py --output E:/seata-artifacts/sdk-host-001 --with-host-deployment
python -B E:/seata-artifacts/sdk-host-001/verify_bundle.py --verify E:/seata-artifacts/sdk-host-001
```

先验证原包，再在另一份副本依照 `DEPLOYMENT.md` 准备部署。旧的 `--output` 不带该选项时保持原默认源码配置。

验收重放：

```powershell
python -B -m unittest discover -s tools/tests -p test_export_sdk.py -v
python -B tools/formal-source-junit/host_deployment_sdk.py
python -B tools/formal-source-junit/validate_host_deployment_sdk.py docs/phase-2/evidence/sdk-host-deployment/20261130_134303_02d02a04
```

新运行器会生成自己的输出目录；独立核验器应指向实际新目录。构建要求已安装的对应工具链/链接器与 registry 缓存，不安装或下载组件。

导出和构建不执行 SQL、迁移、GRANT、账号创建或服务启动。CLI 帮助不证明登记、数据库健康或事务终态。本项不发布 crates.io/GitHub Release，不签发生产部署结论；完整宿主运行包、生产认证/证书、全部写入器、长期负载与完整 WP05–07/Phase 0–7 继续原门禁。
