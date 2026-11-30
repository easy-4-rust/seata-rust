# 搬迁 SDK 宿主的原 TC/MySQL 恢复联试

对应[运行契约](../../sdk-host-runtime-contract.md)，运行器及路径夹具实现提交 `85e86ea9ebef3490ba2b9b16f3d4502e6036ae01`。宿主使用[上轮部署包](../sdk-host-deployment/README.md)已保留的 GNU 二进制，SDK 来源仍为 `11fb43c695ebc845b08f620cdcbbda2ce6553901`。没有回退到仓库重新构建的宿主。

## 实际资产与运行

包内读取十一份选定迁移（含受信 012 过程）、三个分离授权模板和两个配置示例，共十六项。原字节与来源 Git 对象核对，实际渲染器再记录其读入路径和摘要。运行时仅填写自有端点、账号、证书路径、实际业务表 `rm_host_records` 及日志预算，源包和保留二进制保持不变。原 Java TC/MySQL DDL、业务生产者与 TLS 记录器仍属于原自有夹具，不把它们计作 SDK 的生产宿主能力。

| 证据 | 结果 |
|---|---|
| `20261130_140620_c382b885` | Rust 1.99 包内正常 GNU 宿主，Commit/Rollback 两笔原 TC 全局事务通过。 |
| `20261130_140630_cc39600b` | Rust 1.85 相同两笔通过。 |
| 两包 `sdk-deployment.json`、`privileges/template-sources.json` | 宿主二进制绑定原搬迁构建，十六项包内资产及实际模板路径/摘要核验；SDK 原包结束后仍通过完整核验。 |
| 两包原 TC、TLS、数据库、journal 与进程记录 | Linux 原 Java TC/MySQL、数据库 X509、TC mTLS、UID 65532/零能力/只读配置及独立 journal 实际运行；首宿主强杀后第二宿主拒绝改写 Undo，恢复原字节后沿原分支继续。 |
| 两包 `permission-denied.json` 等 | 各 50 次真实权限拒绝，共 100 次。撤销 Undo DELETE 后实际 1142、同 PID 不就绪且 Pending/原摘要/Undo/业务不推进，恢复权限后原分支完成。原 Java Undo parser、SHA、精确锁/身份及物理终态继续独立核对。 |
| `audit/evidence-controls.json` | 八项重算 catalog 的篡改拒绝，原包前后及证据副本基线通过。覆盖源资产路径、来源提交、宿主身份、实际模板来源、挂载、进程名、权限记录和摘要。 |
| `audit/validation.json` | 最终共四笔原全局事务；两版 Windows TLS 测试各 9 passed / 5 ignored、受影响 TLS 目标严格 Clippy 通过。忽略的 Linux 对端入口在上述实际容器场景另行执行，不能把忽略计为通过。本轮未重跑完整 Rust workspace。 |

原验证器保留全部数据/TLS/身份约束。SDK 模式的工作和 journal 挂载必须精确位于本次 E 盘 owner 目录；其他旧模式继续要求原 D 盘边界。进程身份按原 ELF 名称的 Linux comm 字段核对，不以固定的旧文件名掩盖包内重命名。私钥仅存 E 盘运行目录，归档只有公开证书及路径，不发布私钥材料。

首次 `20261130_140213_d226eac8` 被旧证书夹具的 D 盘限定拒绝，尚未创建数据库容器；当前证书导出显式允许 D/E 两个自有前缀。`20261130_140340_cadf34da` 为中间探索包，均不计入上表最终四笔验收。

## 重放

先按[SDK 部署材料验收](../sdk-host-deployment/README.md)得到实际搬迁构建；宿主构建 JSON 放在首段，随后拼接当前原生产者/TC TLS 对端的真实 GNU Cargo JSON，保持原记录与首个 build-finished 边界。构建命令与合并脚本保留在本包 audit。

```powershell
python -B tools/formal-source-junit/linux_rm_host_recovery.py --build-json D:/Temp/seata-sdk-host-runtime-199-combined.jsonl --build-log D:/Temp/seata-sdk-host-runtime-199-combined.stderr --version 1.99 --database-tls --tc-mtls --isolated-host --least-privilege --deployment-evidence docs/phase-2/evidence/sdk-host-deployment/20261130_134303_02d02a04
python -B tools/formal-source-junit/validate_sdk_host_runtime.py docs/phase-2/evidence/sdk-host-runtime/20261130_140620_c382b885
```

1.85 使用对应的原构建文件和版本。运行器生成新目录，验证器应指向实际新输出。原 mTLS 总核验还需要真实 Windows TLS/对端回归日志，附加脚本使用各自实际 stdout，不改写数量；本次脚本及原日志保留在 audit。验证要求被测资产、保留二进制及执行源码仍与记录一致。

这是自有部署参考环境的选定链路验收；没有自动修改用户生产环境。正常宿主仍无业务 DML 入口，只有业务生产者显式启用实验阶段一提交。全部写入器封闭、完整 SQL、证书生命周期/生产服务、长期负载与完整 WP05–07/Phase 0–7 仍开放。
