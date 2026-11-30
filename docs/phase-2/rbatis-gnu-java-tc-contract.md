# rbatis GNU 与原 Java TC 联合验收

沿用[rbatis 契约](rbatis-mysql-contract.md)、分页及派生 COUNT 的既有边界，不改变产品接口、默认 COMMIT、Java Undo 或 SHA 格式。本增量补充 Linux 运行证据，规格事实源仍为原架构及 WP05/WP07。

## 验收行为

- Rust 1.99 与 1.85 分别编译 `x86_64-unknown-linux-gnu` 的真实 `live_rbatis_mysql_java` 测试；校验 ELF 与嵌入编译器身份，不把 Windows 二进制结果计入 GNU。
- 固定 Ubuntu 镜像中的 GNU 子进程与固定 MySQL 共享网络命名空间，通过真实透明记录器连接固定原 Java TC；原 TC 继续在 Windows 运行，此增量不声称 Java TC 本身在 Linux 运行。
- 两版各执行原 INSERT/UPDATE/DELETE 的 Commit、Rollback：共十二笔全局事务，每笔原事务执行普通、原生分页、HTML 与派生 COUNT 检查。业务、Java Undo、同事务 SHA、精确全局锁、原分支回调及物理终态沿用原独立验证器。
- GNU 客户端根文件系统只读，仅自有见证目录可写，二进制只读挂载；记录真实容器 ID、内核 PID、镜像、网络、环境、挂载及退出清理。两版分类测试和严格 Clippy 必须实际执行。
- 不扩大受支持 SQL、插件、写入器或生产准入，不以此关闭完整 WP05/WP07、Phase 0–7。

## 执行

```powershell
python -B tools/formal-source-junit/native_rbatis_mysql.py --derived-pages --gnu
python -B tools/formal-source-junit/validate_rbatis_mysql.py <实际输出目录> --full
```

GNU 编译使用现有已验证的本机交叉编译工具链、固定缓存及 Rust 1.85 标准库，不安装组件。工作目录和数据库数据位于 E 盘。结束时只删除经镜像与 owner 标签核验的本次自有容器，保留原始证据和数据库目录。证据目录生成成功后仍需独立运行验证器及反例检验。
