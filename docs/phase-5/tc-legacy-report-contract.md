# 原 Java 默认 AT 分支报告兼容

基线 `288e93d3fa17c731f19f02a9e5c4ca737b3343cc`。Java2.5 TCC实际联试证明原延迟报告被拒绝，业务/Fence已提交；该现场不能当作通过。修复延续Phase5原客户端兼容和既有显式身份授权，不更改公开模型、凭据格式、持久结构或原SDK。

1. 固定原AbstractResourceManager.branchReport不设置传入branchType，BranchReportRequest保持默认AT，resourceId为空；原JavaTC AbstractCore.branchReport按XID/branchId取得原会话并更新状态/上下文，不用报告模式替换持久分支类型。
2. Rust TC仅在报告模式为AT且resourceId缺省、持久类型为TCC或XA时兼容默认类型。正常模式相同的报告保持；其他模式错配、明确非空resourceId下的类型错配和Saga不扩大兼容。
3. 无论是否兼容，始终核对RM角色、原全局组、持久分支拥有者、原资源授权和当前连接已登记资源。凭证有效但未登记该资源的新连接也必须拒绝。不得通过报告变更原模式、资源或拥有者；只更新原状态和applicationData。
4. 先实际执行MySQL/原生服务回归，确认修复前因默认AT报告被拒绝而RED，非编译/准备失败；修复后双Rust1.99/1.85完成TCC/XA/AT正常和兼容报告共6项、越权/类型/资源/连接目录拒绝共16项，拒绝不改版本/上下文，成功仅原分支更新。
5. 新生产代码须经过双工具链工作区及目标严格检查、GNU真实数据库服务回归，并以新GNU制品重跑原Java TCC。旧602输入GNU证据仅对应修复前源码，不能继续冒充修复后执行来源。
6. 保留原Java消息字节和原上下文格式；真实联试及反例核验必须识别报告默认AT与原持久TCC的差异，不能在桥接器或SDK改写类型来通过。

本项不放宽认证/注册目录，也不宣称JavaSDK本身已修复默认类型；完整模式/故障/Phase5–7仍继续。
