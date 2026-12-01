# 原始 TC 2.5.0 的 GNU AT 宿主恢复

延续正常宿主、2.5.0 AT 恢复及 GNU 版本矩阵契约。本增量补齐 GNU 恢复，不把 Windows 恢复或 GNU 正常方向矩阵当作本项运行证明。

1. Rust 1.99/1.85 × commit/rollback，共四笔原全局事务及四个原 AT 分支。沿用原生 rbatis 生产者，在同一 AT 本地事务持久化业务、原 Java Undo 字节和 SHA-256；原阶段一 RM 关闭后由独立正常功能宿主处理原 TC 回调。
2. 客户端和宿主均为实际 GNU ELF；宿主不得启用 experimental_changed_commit。固定原始 TC 2.5.0、旧入口、只读依赖和驱动，不加载 overlay。生产者、两代宿主、原 TC 和 MySQL 的实际容器、命令、源码、配置、身份和生命周期分别保留。
3. 第一宿主持久 Pending 后，确认其仍在运行并观察原控制行的真实 SQL 等待，再发送实际 SIGKILL；退出 137 且非 OOM。原生产者正式重开同一日志的完整原身份得到 Pending，然后只在原 Undo 末尾增加合法 JSON 空格。
4. 第二正常宿主必须拒绝被改写的 Undo；实际原回调返回可重试失败，业务仍为阶段一值、控制记录未终结、原摘要不变。恢复精确原字节后，由同一个第二宿主、同一 PID/启动时间、同一日志和原分支完成；Begin/Register/End 各一次，TC 自身负责回调重试。
5. 独立核对原帧、原始/改写/恢复字节及校验和、控制终态、业务值、原 TC/锁/有效 Undo 清理、原 Pending 前缀和 Completed。第二宿主收到 SIGTERM 后干净退出，监听关闭，生产者使用正式存储重开原完整身份得到 Completed。不得仅凭 Finished、缺行或退出码推断成功。
6. 非 root、只读根目录、cap-drop ALL、no-new-privileges、PID/内存预算；宿主配置和二进制只读，仅日志挂载可写。所有可写业务现场绑定 D/E，端口仅回环，按完整 owner 清理。四份原 Undo 经原始 Java 2.5.0 parser 核对精确语义；完整重算摘要后的强杀/身份、Undo/SHA、拒绝、同进程恢复、正式重开、隔离及终态反例必须实际拒绝，还原正例通过。

该恢复不关闭 GNU TCC/XA 恢复、安全/故障组合、完整版本矩阵、WP05/WP07/Phase4、生产门禁或 Phase5–7。
