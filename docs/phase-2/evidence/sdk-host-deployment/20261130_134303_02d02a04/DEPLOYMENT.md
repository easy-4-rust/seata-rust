# 显式 MySQL RM 宿主部署材料

来源提交：11fb43c695ebc845b08f620cdcbbda2ce6553901。这是正常功能宿主的源码和部署材料，不包含已认证的生产部署、
数据库、Java TC、系统服务安装器、部署证书/私钥或环境文件。随源码保留的公开测试材料只供测试。
导出器不会执行 SQL 或启动服务。

## 构建

先独立核验原包：`python -B verify_bundle.py --verify .`。保留原包，搬迁并在另一份副本构建。
从 `sdk` 运行 `cargo +1.85.0 build --offline --locked -p seata-mysql-rm-host`。
本机必须已有相应 Rust 工具链、链接器及 registry 缓存；离线导出包不是完整 vendor。
需要 Linux 程序时在已有受支持的 GNU 工具链上构建；不要把 Windows exe 用作 Linux 运行证据。
正常宿主不启用 experimental_changed_commit，也没有业务 DML 入口。

## 准备

1. 管理员按批准的版本升级路径选择 `sdk/crates/seata_db_mysql/migrations` 中的迁移，
   预建 Java Undo、业务表及资源/JDBC 绑定。不要对已有库盲目执行全部 SQL 或自动改写绑定。
2. 用 `sdk/deploy/mysql/at_metadata_grants.sql.in`、`at_writer_grants.sql.in`、
   `at_rm_grants.sql.in` 配置既有分离账号。逐项审查模板变量，逐表授权，独立检查完整 SHOW GRANTS；
   模板不删除旧角色/全局权限，不自动创建账号或安装 DEFINER 过程。不要由业务请求替换模板。
3. 复制 `sdk/examples/mysql_rm_host/host_config.example.json` 与
   `sdk/crates/seata_client/examples/client_config.json` 到私有配置目录，替换真实端点、账户、
   SAN、路径、JDBC 配置及全部业务表清单。客户端角色为 rm 或 tm_and_rm。
4. MySQL REQUIRE X509 需要 CA 和成对的 client_certificate_pem/client_private_key_pem；
   它们是数据库 PEM 身份，与 tc_tls 的 DER 身份独立。验证服务端 SAN，不回退明文。
   凭据渠道提供配置指定的密码/探针令牌环境变量与只读私钥文件，不在命令参数、源码包或日志中填秘密。
5. 由部署者准备专有分支日志父目录及权限，例如 Linux 的 /var/lib/seata-rust；
   同一 journal 不能被两个正常宿主同时拥有。启用日志轮转时使用独立的新目录。

## 运行与恢复

把正常构建的可执行文件与两份配置的绝对路径交给宿主：
`seata-mysql-rm-host --client-config <绝对客户端配置路径> --host-config <绝对宿主配置路径>`。
保留正常功能构建及原迁移状态；仅有构建或 started 输出不等于事务已经完成。

同一 Bearer 令牌访问显式回环探针 /livez、/readyz 和 /metrics。readyz 还要求原登记及
数据库绑定采样有效；示例的 at_permissions 启用业务表权限准备采样，但不执行该 DML。
配置缺表、撤权、失去绑定或采样过期均须保留不就绪，不用反复启动掩盖故障。

Windows Ctrl-C/Ctrl-Break、Unix SIGINT/SIGTERM 进入原清理路径。受控父进程可显式启用
--stdin-shutdown；停止请求不等于资源已关闭，保留原 Pending、XID/BranchId、Undo 和摘要。
恢复权限或正确材料后交由原 TC 重试同一分支，不删除历史、重放业务或自行驱动全局结束。

## 原提交参考

原字节 README 的仓库 docs 链接不代表完整历史证据也随包导出；完整契约使用以下固定来源：

- [宿主说明](https://github.com/easy-4-rust/seata-rust/blob/11fb43c695ebc845b08f620cdcbbda2ce6553901/examples/mysql_rm_host/README.md)
- [分离授权](https://github.com/easy-4-rust/seata-rust/blob/11fb43c695ebc845b08f620cdcbbda2ce6553901/deploy/mysql/README.md)
- [权限健康](https://github.com/easy-4-rust/seata-rust/blob/11fb43c695ebc845b08f620cdcbbda2ce6553901/docs/phase-2/mysql-rm-host-access-health-guide.md)
- [恢复与功能矩阵](https://github.com/easy-4-rust/seata-rust/blob/11fb43c695ebc845b08f620cdcbbda2ce6553901/docs/phase-2/v1-feature-matrix-and-recovery-guide.md)

全部写入器控制、长期负载、生产证书/凭据运维、完整 WP05–07 与后续阶段仍按原门禁验收。
