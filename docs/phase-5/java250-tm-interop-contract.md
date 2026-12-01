# Phase 5：原 Java 2.5 TM 网络互操作首组

1. 从固定官方 2.5.0 来源原文编译 DefaultTransactionManager，使用发行版原 seata-core/serializer/config/discovery 及依赖；不替换原 SDK 类或编码器。记录类加载来源及源码/依赖摘要。
2. 明确使用 file 注册发现、单端点和无合并 TM 配置；原 SDK 自行产生注册、Begin/Commit/Rollback/Status。显式自有回环到 mTLS 字节透传适配器验证 TC SAN 与客户端证书；不改写帧或身份，不声称 Java SDK 原生 TLS 支持。
3. 独立真实 Rust TC 及 MySQL，显式证书授权绑定原 Java 应用/组/角色。验证原 TM 创建两个不同 XID，提交/回滚及状态查询正确；独立 SQL 核对终态、版本、回执和无剩余参与者/锁。
4. 归档原生双向帧并独立解码/核对请求和响应 ID/字段、原 XID 及状态。停止回收 Java/适配器、TC 和独占数据库。失败现场保留，不以 codec 单测或模拟响应替代 SDK 网络请求。
5. 本组只是原 Java TM 的明确传输/无合并配置，不代表默认合并、原 Java RM/真实 SQL、多端点、故障恢复、Java 直接 TLS、Go 或全计划完成。

后续默认合并增量以 [合并执行契约](tc-merged-dispatch-contract.md) 为准，扩展为无合并/默认合并双配置及八并发调用。首组两个 XID 的历史范围保持不变；新现场每组十个 XID、三十次原 SDK 调用，独立解码父子编号和 SQL 终态/摘要/回执。默认合并必须实际观察到多子请求帧，不能只检查配置为 true。
