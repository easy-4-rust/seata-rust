# 正常 RM 进程的可选有界文件日志

延续 WP07 既有日志订阅、六计数导出与单文件 sink 契约；不修改七种正式事件模板，不新建并行日志实现。

宿主文档新增可选 structured_logs：绝对 path、capacity、maximum_record_bytes、maximum_file_bytes、records_per_sync、sync_interval_ms、shutdown_timeout_ms。缺省不创建文件、不安装 subscriber、不输出日志指标，保留原启动/停止 JSON 协议。所有预算按原构造器校验，关闭等待为 1–60000ms；配置校验不得创建文件。

可执行进程在数据库连接前显式安装一次进程级 subscriber；库调用 MySqlRmHost::start 本身不安装或替换全局 subscriber。显式 start_process_logging 返回拥有 sink 的生命周期控制器，调用者负责在业务资源关闭后关闭它。文件使用 create_new，拒绝既有文件和符号链接，不截断、不追加、不自动选择新路径；Unix 创建权限为 0600，目录与留存由部署者提供。错误不包含路径、记录或底层错误原文。

正常宿主指标组合增加既有六条日志计数。关闭先停止业务和探针，再请求日志停止、排空与最终 sync_all；超时或 I/O 错误不得报告 clean stop。业务清理与日志清理均失败时保留原业务错误并额外标记 structured_logs_cleanup_failed；仅日志失败返回固定日志阶段。SIGKILL 不声称排空或最后记录同步，重启必须给新的显式日志文件路径，原分支日志保持原路径。

仅启用日志的 clean stopped JSON 增加 structured_logs 确认报告：written_records、synchronized_records、written_bytes、sync_operations。未启用时字段缺席。报告来自同一文件任务的最终返回值；原文件字节和行数须独立比对，不把排队 accepted 误记为持久化。

验收包括旧配置兼容、预算/路径拒绝且无文件创建、既有文件原字节保持、独立进程安装冲突、日志容量失败的独立退出、启动失败后的日志收尾、真实 Linux 原 TC/数据库权限与 Undo 拒绝记录、敏感哨兵不出现、SIGTERM 同步及双 Rust 验证。生产轮转/保留、远程采集、容量与完整 WP07/Phase 5–7 继续开放。
