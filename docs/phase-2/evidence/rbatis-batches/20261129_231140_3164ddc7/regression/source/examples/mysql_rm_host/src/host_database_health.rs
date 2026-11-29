use seata_at::MySqlJdbcProfile;
use seata_db_mysql::MySqlDataSource;
use seata_observability::ReadinessDependency;
use std::time::Duration;
use tokio::{
    task::JoinHandle,
    time::{sleep, timeout},
};

/// 串行、有界的原数据源绑定检查拥有者；关闭或丢弃撤销状态并取消任务。
/// 对应 Java: 数据源健康与服务容器生命周期职责；Rust 宿主扩展。
pub(crate) struct HostDatabaseHealth {
    dependency: ReadinessDependency,
    worker: Option<JoinHandle<()>>,
}
impl HostDatabaseHealth {
    /// 参数为原数据源与 JDBC 配置；完成首个有界采样并返回观察任务拥有者。
    pub(crate) async fn start(source: MySqlDataSource, profile: MySqlJdbcProfile) -> Self {
        let dependency = ReadinessDependency::new();
        Self::check(&source, profile, &dependency).await;
        let state = dependency.clone();
        let worker = tokio::spawn(async move {
            loop {
                sleep(Duration::from_secs(1)).await;
                Self::check(&source, profile, &state).await;
            }
        });
        Self {
            dependency,
            worker: Some(worker),
        }
    }

    async fn check(
        source: &MySqlDataSource,
        profile: MySqlJdbcProfile,
        state: &ReadinessDependency,
    ) {
        if matches!(
            timeout(Duration::from_secs(2), source.verify_at_binding(profile)).await,
            Ok(Ok(()))
        ) {
            state.mark_healthy_for(Duration::from_secs(3));
        } else {
            state.mark_unhealthy();
        }
    }

    /// 无参数；返回不含数据源或任务权限的就绪依赖采样。
    pub(crate) fn dependency(&self) -> ReadinessDependency {
        self.dependency.clone()
    }

    /// 消耗拥有者；先撤销采样，再取消并等待观察任务，禁止后台继续占用连接。
    pub(crate) async fn shutdown(mut self) {
        self.dependency.close();
        if let Some(worker) = self.worker.take() {
            worker.abort();
            let _ = worker.await;
        }
    }
}
impl Drop for HostDatabaseHealth {
    fn drop(&mut self) {
        self.dependency.close();
        if let Some(worker) = self.worker.take() {
            worker.abort();
        }
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used)]
mod tests {
    use super::HostDatabaseHealth;
    use seata_observability::ReadinessDependency;
    use std::time::Duration;

    async fn owner() -> (
        HostDatabaseHealth,
        tokio::sync::oneshot::Receiver<()>,
        ReadinessDependency,
    ) {
        let dependency = ReadinessDependency::new();
        assert!(dependency.mark_healthy_for(Duration::from_secs(30)));
        let (sender, receiver) = tokio::sync::oneshot::channel();
        let worker = tokio::spawn(async move {
            let _owned = sender;
            std::future::pending::<()>().await;
        });
        (
            HostDatabaseHealth {
                dependency: dependency.clone(),
                worker: Some(worker),
            },
            receiver,
            dependency,
        )
    }

    #[tokio::test]
    async fn shutdown_waits_for_observer_and_permanently_revokes_success() {
        let (owner, stopped, dependency) = owner().await;
        owner.shutdown().await;
        assert!(tokio::time::timeout(Duration::from_secs(1), stopped)
            .await
            .unwrap()
            .is_err());
        assert!(!dependency.is_ready());
        assert!(!dependency.mark_healthy_for(Duration::from_secs(30)));
    }

    #[tokio::test]
    async fn drop_cancels_observer_and_permanently_revokes_success() {
        let (owner, stopped, dependency) = owner().await;
        drop(owner);
        assert!(tokio::time::timeout(Duration::from_secs(1), stopped)
            .await
            .unwrap()
            .is_err());
        assert!(!dependency.is_ready());
        assert!(!dependency.mark_healthy_for(Duration::from_secs(30)));
    }
}
