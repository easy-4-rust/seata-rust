# 新 Web 依赖与现有公告命中

本轮 cargo-audit 0.22.2 使用实际更新的 RustSec 数据库 `05e4504a7e156a2c313ce29dd5b4c15cd76ce1dc`，1590 条公告，数据库时间为 2026-11-29T23:07:58+01:00。当前锁与 `3224a901e29182d31a8f6d2b3ddfef24203152dd` 的锁在同一数据库下扫描，均命中以下两项，工具原退出码为 1；未使用 ignore，未将完整锁扫描记作零问题。此处 `--no-yanked` 只关闭额外的撤回包查询，公告检查保留。

当前锁新增 16 个 registry Web 依赖及一个本地 seata-axum 包；原锁所有 package 对象（含版本、校验和、依赖列表）逐项保持，没有借此升级旧依赖。新增包没有 RustSec 公告命中。实际 TM normal 依赖图没有 Axum。

| 原有命中 | 实际锁版本 | 当前配置核对 | 尚未宣称的结论 |
|---|---|---|---|
| RUSTSEC-2026-0620 | curve25519-dalek 4.1.3 | 官方公告说明 4.0–4.1.3 的受影响 AVX-512 路径需 nightly；本轮两版编译器为 stable，缓存源的 ifma 模块及选择分支受 nightly cfg 控制 | 没有升级到已修复的 5.1，也不认证 nightly、自定义强制 cfg 或未来后端 |
| RUSTSEC-2026-0459 | libsqlite3-sys 0.30.1 | Windows 与 GNU 的全工作区 all-features normal/build/dev 实际依赖图均没有 libsqlite3-sys/sqlx-sqlite | 没有修补该可选锁项，也不认证调用者另行启用 SQLite 或打开外来 DB/WAL 的配置 |

上述是所测配置的可达性处置，不能改写原始扫描结果，也不能扩大成依赖整体无漏洞。SQLite 已修复版本 0.39 的 Rust 基线为 1.88，不能为消掉扫描命中而静默违反本项目 1.85 要求。若后续开启相应配置，需要单独升级/维护及实际故障验证。

依据：[RustSec curve25519 公告](https://rustsec.org/advisories/RUSTSEC-2026-0620.html)、[RustSec SQLite 公告](https://rustsec.org/advisories/RUSTSEC-2026-0459.html)。原始当前/基线 JSON、数据库提交、全特性双目标图、stable 编译器输出及缓存构建脚本/后端条件保存在本目录 audit；完整生产安全与后续阶段门禁保持开放。
