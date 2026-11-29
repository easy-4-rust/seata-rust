/// 启用角色的原生登记采样；不是跨池原子快照或业务健康证明。
/// 对应 Java: NettyClientChannelManager 就绪检查；Rust 只读组合视图。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ClientReadiness {
    pub(crate) tm_ready: Option<usize>,
    pub(crate) rm_ready: Option<usize>,
    pub(crate) closed: bool,
}
impl ClientReadiness {
    /// 无参数；返回是否每个启用角色至少有一个已登记代际且没有角色关闭。
    pub fn is_ready(&self) -> bool {
        !self.closed
            && (self.tm_ready.is_some() || self.rm_ready.is_some())
            && self
                .tm_ready
                .into_iter()
                .chain(self.rm_ready)
                .all(|count| count > 0)
    }
    /// 无参数；返回是否任一必需角色的拥有者已经关闭。
    pub fn is_closed(&self) -> bool {
        self.closed
    }
    /// 无参数；返回 TM 就绪代际数，未启用 TM 时为 None。
    pub fn tm_ready_connections(&self) -> Option<usize> {
        self.tm_ready
    }
    /// 无参数；返回 RM 就绪代际数，未启用 RM 时为 None。
    pub fn rm_ready_connections(&self) -> Option<usize> {
        self.rm_ready
    }
}
