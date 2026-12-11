# 原 Go Getty EOF 重建客户端候选

真实 TC SIGKILL 现场 `go-at-linux-tc-crash-20261211_113244_f791efab` 已保留：原决议、分支、锁和 Undo 持久化，TC 同库重启，但 Go 只有原一条连接，RM 没有重登记。固定 Getty 依赖在 EOF 时设置 ignore-reconnect；SDK 保留旧客户端槽位，不重新建立该仍有效端点的客户端。不得改成 RST、手工重登记资源或重新 Begin 来隐藏该缺口。

1. 新增独立 0008 候选，在现有 0007 基线上只修改 SDK SessionManager 的连接生命周期。Getty 依赖、协议/原 Undo、Rust TC 和旧六候选均不改。
2. 每个真实 Getty session 在建立时绑定 SDK 自己的客户端 entry；释放时只触发对应旧 entry 的重建。重建须在独立 goroutine 关闭旧客户端，核对端点仍有效及 entry 仍为当前代际，防止 OnClose 自等待、旧关闭删除新客户端或注册表删除后复活端点。
3. 已有同 entry 的活跃替代 session 时保留它；旧 entry 的迟到 session 不可重新登记。无已管理 owner 的旧测试/调用路径继续原行为，不把 session 数量重复递减。
4. 确定性测试先使用真实回环 TCP/原 Getty 连接，读取首个原注册后以 EOF 关闭，期待同一仍有效端点再次连接；在 0007 基线实际失败。仅应用 0008 后转绿，再测删除端点、旧 entry、重复关闭及仍有活跃 session 的保护。
5. 逐项核对固定归档、每份补丁和明确的源文件差异。随后保持原故障桥接 EOF、250ms 心跳、同一 Go RM 进程，在双 GNU TC 真正 SIGKILL/重启现场完成原 XID/分支恢复；候选组合不计为未修改原上游通过。

更多连接类型、并发注册表变化、gRPC、完整 SDK 与 Phase 5–7 仍需独立验收。
