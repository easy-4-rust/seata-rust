use std::path::PathBuf;

/// 两份独立文档路径及显式 stdin 控制选择，不携带凭据。
/// 对应 Java: 服务启动参数职责；Rust 宿主扩展。
pub struct HostArguments {
    pub(crate) client_config: PathBuf,
    pub(crate) host_config: PathBuf,
    pub(crate) stdin_shutdown: bool,
}
impl HostArguments {
    /// 无参数；返回是否显式启用受控 stdin 停止协议。
    pub fn stdin_shutdown(&self) -> bool {
        self.stdin_shutdown
    }
}
