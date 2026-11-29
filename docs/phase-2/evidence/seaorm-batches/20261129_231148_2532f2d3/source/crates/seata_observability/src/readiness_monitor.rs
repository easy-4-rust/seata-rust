use seata_client::ClientReadinessSampler;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};

/// 组合登记采样与单向排空标志的只读探针来源，不保留客户端拥有权。
/// 对应 Java: 客户端登记检查与容器关闭就绪门禁的组合职责。
#[derive(Clone)]
pub struct ReadinessMonitor {
    source: ClientReadinessSampler,
    accepting: Arc<AtomicBool>,
    dependencies: Vec<crate::ReadinessDependency>,
}

impl ReadinessMonitor {
    /// 参数为 SDK 只读登记来源；返回初始允许服务的监视器，实际就绪仍需登记成功。
    pub fn new(source: ClientReadinessSampler) -> Self {
        Self {
            source,
            accepting: Arc::new(AtomicBool::new(true)),
            dependencies: Vec::new(),
        }
    }

    /// 参数为显式依赖采样；返回要求该依赖同时新鲜成功的监视器，既有关闭标志保持共享。
    pub fn with_dependency(mut self, dependency: crate::ReadinessDependency) -> Self {
        self.dependencies.push(dependency);
        self
    }

    /// 无参数；单向撤销所有克隆的就绪资格，不关闭业务客户端或修改 Pending。
    pub fn close(&self) {
        self.accepting.store(false, Ordering::Release);
    }

    /// 无参数；返回尚未开始排空的标志，不代表登记或数据库健康。
    pub fn is_accepting(&self) -> bool {
        self.accepting.load(Ordering::Acquire)
    }

    /// 无参数；返回登记及显式依赖采样有效且没有排空的结果，不授予请求能力。
    pub fn is_ready(&self) -> bool {
        // 先采样登记，再读取关闭标志，避免已观察到排空后继续发布该次就绪。
        let registered = self.source.snapshot().is_ready();
        registered
            && self
                .dependencies
                .iter()
                .all(crate::ReadinessDependency::is_ready)
            && self.is_accepting()
    }
}
