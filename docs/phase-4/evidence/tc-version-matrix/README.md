# 固定 TC 版本兼容矩阵：原始 2.5.0 产物准备

本项对应 WP07 的固定 Java TC 版本矩阵。完整矩阵保持开放；当前新增 **2.5.0 原始发布物准备**，新增运行事务数为 **0**。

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

后续仍须在固定 2.5.0 TC 上执行双 Rust 的 TM/RM、AT/TCC/XA 提交、补偿、恢复及原帧/数据库核验，再与既有 `cba73e1` 原 TC 现场组成明确版本矩阵。该准备项不关闭完整版本兼容性、WP07、生产门禁或其余全计划。
