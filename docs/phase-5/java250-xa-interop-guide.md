# 原 Java 2.5 XA 两阶段互操作

[验收契约](java250-xa-interop-contract.md)已由双GNU Rust1.99/1.85与原Java2.5 XA客户端完成正常提交／回滚。原DataSourceProxyXA、ConnectionProxyXA、ResourceManagerXA和MySQL JDBC驱动实际执行数据库XA操作，没有替换原SDK或代答回调。

| GNU TC | 原全局动作 | PREPARE后金额 | 最终金额 | 原分支 | TC状态 |
|---|---|---|---|---|---|
| 1.99 | commit | 100 | 93 | 4 | 9 |
| 1.99 | rollback | 200 | 200 | 6 | 11 |
| 1.85 | commit | 100 | 93 | 4 | 9 |
| 1.85 | rollback | 200 | 200 | 6 | 11 |

两组为独立TC/数据库；相同数值标识不能跨组视为同一事务。每组两个原XID，最终修订各为6、共12条元数据回执，XA RECOVER、分支/锁/claim/Undo均为空。

## 原 Java XA 语义

原XABranchXid格式号为9752（0x2618），gtrid是原全局XID字节，bqual是`-分支号`。MySQL实际收到独立三字段的XA START/END/PREPARE，独立XA RECOVER核对格式、两段长度与原字节；不能套用Go客户端的组合单gtrid格式。

原Java XA正常PREPARE后不发送AT式的成功BranchReport，TC分支保持Registered=1、全局修订2。此差异按固定源码及原帧保留。默认TM/RM合并配置不变，每版8个合并请求帧、10个非登记请求/响应对（含两个原分支回调）。每原XID分别要求正确的Commit或Rollback请求，不能只核对全组各有一次决议。

四阶段原始RR一致性快照和派生数据逐字核对，PREPARE后外部仍读到原金额，证明业务尚未提前提交。SQL日志确认同一物理连接XA START→UPDATE→XA END→XA PREPARE，后续原回调在另一连接执行XA COMMIT或XA ROLLBACK；每条业务UPDATE一次，没有普通COMMIT、Undo补偿或手工观察器XA动作替代。

## 独立审计

- [总审计](evidence/java250-xa-interop-20261211_141256_df5e44f9/audit.json)，[1.99现场](evidence/java250-xa-interop-20261211_141256_df5e44f9/)及[1.85现场](evidence/java250-xa-interop-20261211_141336_3cfe98a2/)。原Java进程PID分别53636、68700，均正常退出，GNU TC为容器PID1并正常停止；六个拥有者容器清理且核对不存在。
- 每版324个执行输入与待提交字节相符，GNU TC复用原602输入制品。核对217个实际运行依赖、219个原客户端源码、74个原文编译模块/资源及所有实际类来源。原发行包223个文件/212个JAR、固定Git3575个源码文件与发行归档的完整来源校验继续通过，未声称PGP签名验证或可重现构建。
- 每版19项离线复制证据反例均拒绝，共38项：XA类型/资源归属、错误prepared标识/编码、提前可见、PREPARE缺失、普通COMMIT替代、错误最终动作、物理连接拆分、业务重放、回调身份/终态和交换两原XID的合并TM决议。
- 独立审查发现的逐XID决议类型缺口已修正，新增实际合并字节交换反例后两版总审计重新执行通过。
- [清理回归](evidence/java250-xa-cleanup-20261211_141947_b4873304/result.json)执行真实finally AST，模拟原始失败仍停止Java进程并保留同一个异常对象。该项是模拟进程钩子；真实容器清理由上述两组实际运行独立核对。

原D盘Java缓存已缺失，本次先从固定官方发行URL/Maven坐标恢复原版本，并逐项核对既有SHA-256和客户端源码对应关系，再执行联试；没有安装/升级CLI或更换SDK。Caffeine旧来源记录中的C盘缓存路径属于历史说明，本次恢复来自固定Maven下载，另有恢复记录，不冒充新缓存读取。

Rust生产、Java SDK和依赖版本、数据库结构、原Undo格式均未改变。本次未重跑完整Rust工作区。显式mTLS桥接不代表Java SDK原生TLS；JavaTCC、XA宕机/数据库恢复、更多资源/SQL及完整Phase5–7仍开放，全计划未完成。
