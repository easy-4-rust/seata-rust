# HTTP XID 传播

事实源：原架构 §5.2 P0「跨 Rust/Java RPC 传播」、正式 TM 的 Participant/Launcher 权限和 RootContext 作用域契约。当前阶段为增量实施；不初始化第二套规格体系。

1. 提供框架无关的 HTTP 头适配 API，名称与固定原 Java `RootContext.KEY_XID` / `TransactionPropagationInterceptor` 一致，为 `TX_XID`，头名 ASCII 大小写不敏感。调用者必须提供全部同名字段，不能先用 `get` 丢弃重复字段。没有头表示无事务，不继承执行线程或外层请求的身份。
2. 入站只产生 Participant，未知业务期限，不把外部 XID 当成 Launcher 凭证。原字节不 trim、不大小写转换、不 URL 编解码。当前 HTTP 文本配置只接受可打印 ASCII 及内部空格；保持原 XID 的 32767 字节边界，拒绝空值、边界空白、控制字符、非 ASCII 和逗号合并值。更宽的协议 XID 不因 HTTP 配置而改变其类型校验。
3. 同名 TX_XID 即使相同也拒绝。AT 配置仅允许缺省或单个精确 `TX_BRANCH_TYPE: AT`；其他分支类型、重复分支字段、任何 `TX_LOCK` 均拒绝，不把未实现的传播模式降格执行。错误和 Debug 不包含原头值或 XID。
4. 服务端 scope 在校验成功后才在绑定上下文内调用业务 future 工厂；异步返回、错误、panic、取消都恢复外层。不创建全局事务、不结束外部事务，不隐式传播给 spawn。头缺失作用域会清空外层身份再恢复。校验失败不能执行工厂。
5. 客户端 inject 读取当前任务上下文，原样替换全部旧 TX_XID；无当前事务时删除旧 XID。先验证再修改，失败时头集合完全不变。其他头保持原顺序及字节，支持的 AT 头保持原样。身份及非 HTTP 表达值只通过错误种类报告。
6. Rust 1.99/1.85 验证边界、重复/合并字段、外部参与方无全局结束权、交错任务/取消和入站工厂时序；固定原 Java 拦截器、原 RootContext 与实际回环 HTTP 双向传播核对头名和原字节。网络测试传输夹具不声称已经实现 Axum/Tonic/Spring 自动配置、认证、完整生产部署或跨语言数据库故障总门禁。应用先验证信任边界，再调用此 API；XID 不提供身份认证。
