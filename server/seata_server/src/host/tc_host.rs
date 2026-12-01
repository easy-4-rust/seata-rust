use super::{
    tc_host_input::{read, TcHostInput},
    tc_host_schema::TcHostSchema,
};
use crate::{
    MySqlTransactionStore, RetryPolicy, TcAccessPolicy, TcHostError, TcServer, TcServerConfig,
    TcTlsConfig,
};
use sqlx::{
    mysql::{MySqlConnectOptions, MySqlPoolOptions},
    MySqlPool,
};
use std::{fmt, net::SocketAddr, path::Path, sync::Arc, time::Duration};
use tokio::{
    net::TcpListener,
    sync::{oneshot, watch},
    task::JoinSet,
};
/// 已静态校验的独立 TC 宿主配置，运行时显式拥有存储、监听和恢复任务。
/// 对应 Java: org.apache.seata.server.Server 启停装配职责；Rust 宿主扩展。
pub struct TcHost {
    pub(super) database: MySqlConnectOptions,
    pub(super) tls: TcTlsConfig,
    pub(super) config: TcServerConfig,
    pub(super) policy: TcAccessPolicy,
    pub(super) retry: RetryPolicy,
    pub(super) database_connections: u32,
    pub(super) shutdown_timeout: Duration,
    pub(super) address: SocketAddr,
}
impl TcHost {
    /// 参数为 JSON 配置路径；返回本地校验后的宿主，读取最多 256 KiB，不连接数据库或监听。
    pub fn load(path: &Path) -> Result<Self, TcHostError> {
        let path = path.canonicalize().map_err(|_| TcHostError::Io)?;
        let base = path.parent().ok_or(TcHostError::Invalid)?;
        let input: TcHostInput = serde_json::from_slice(&read(
            base,
            path.to_str().ok_or(TcHostError::Invalid)?,
            262144,
        )?)
        .map_err(|_| TcHostError::Invalid)?;
        input.build(base)
    }
    /// 无参数；仅在空数据库安装迁移，成功返回空值；非空或部分现场拒绝，失败不自动删除。
    pub async fn migrate_fresh(&self) -> Result<(), TcHostError> {
        tokio::time::timeout(
            Duration::from_secs(60),
            TcHostSchema::migrate(&self.database),
        )
        .await
        .map_err(|_| TcHostError::Database)?
    }
    /// 参数为停止信号及一次 ready 通知；监督监听和调度，返回停止或后台失败的结果。
    /// 停止或后台失败均关闭同级任务，超时硬取消返回失败，不推断任何在途业务结果。
    pub async fn run(
        self,
        mut shutdown: watch::Receiver<bool>,
        ready: oneshot::Sender<SocketAddr>,
    ) -> Result<(), TcHostError> {
        if *shutdown.borrow() || shutdown.has_changed().is_err() {
            return Ok(());
        }
        let pool = tokio::select! {biased;_=wait_stop(&mut shutdown)=>return Ok(()),pool=tokio::time::timeout(Duration::from_secs(10),MySqlPoolOptions::new().max_connections(self.database_connections).acquire_timeout(Duration::from_secs(10)).connect_with(self.database.clone()))=>pool.map_err(|_|TcHostError::Database)?.map_err(|_|TcHostError::Database)?};
        let result = self.run_pool(&pool, shutdown, ready).await;
        tokio::time::timeout(self.shutdown_timeout, pool.close())
            .await
            .map_err(|_| TcHostError::Shutdown)?;
        result
    }
    async fn run_pool(
        &self,
        pool: &MySqlPool,
        mut shutdown: watch::Receiver<bool>,
        ready: oneshot::Sender<SocketAddr>,
    ) -> Result<(), TcHostError> {
        let setup = async {
            tokio::time::timeout(Duration::from_secs(10), TcHostSchema::verify(pool))
                .await
                .map_err(|_| TcHostError::Database)??;
            let listener = TcpListener::bind(self.address)
                .await
                .map_err(|_| TcHostError::Runtime)?;
            let server = Arc::new(
                TcServer::new(
                    self.config,
                    MySqlTransactionStore::new(pool.clone()),
                    self.policy.clone(),
                )
                .map_err(|_| TcHostError::Runtime)?,
            );
            Ok::<_, TcHostError>((listener, server))
        };
        let (listener, server) =
            tokio::select! {biased;_=wait_stop(&mut shutdown)=>return Ok(()),result=setup=>result?};
        if *shutdown.borrow() {
            return Ok(());
        }
        let scheduler = server
            .retry_scheduler(self.retry)
            .map_err(|_| TcHostError::Runtime)?;
        let (stop, receiver) = watch::channel(false);
        let mut tasks = JoinSet::new();
        let tls = self.tls.clone();
        let scheduling = receiver.clone();
        tasks.spawn(async move {
            server
                .serve_tls(listener, tls, receiver)
                .await
                .map_err(|_| TcHostError::Runtime)
        });
        tasks.spawn(async move {
            scheduler
                .run(scheduling)
                .await
                .map_err(|_| TcHostError::Runtime)
        });
        let result = if ready.send(self.address).is_err() {
            Err(TcHostError::Io)
        } else {
            tokio::select! {biased;_=wait_stop(&mut shutdown)=>Ok(()),_=tasks.join_next()=>Err(TcHostError::Runtime)}
        };
        // 任一后台任务结束后都通知同级停止，仍排空全部拥有的任务再关闭数据库池。
        let _ = stop.send(true);
        let draining = async {
            let mut failed = false;
            while let Some(result) = tasks.join_next().await {
                if !matches!(result, Ok(Ok(()))) {
                    failed = true;
                }
            }
            if failed {
                Err(TcHostError::Runtime)
            } else {
                Ok(())
            }
        };
        match tokio::time::timeout(self.shutdown_timeout, draining).await {
            Ok(drained) => {
                drained?;
                result
            }
            Err(_) => {
                tasks.abort_all();
                while tasks.join_next().await.is_some() {}
                Err(TcHostError::Shutdown)
            }
        }
    }
}
impl fmt::Debug for TcHost {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("TcHost").finish_non_exhaustive()
    }
}

async fn wait_stop(shutdown: &mut watch::Receiver<bool>) {
    loop {
        if *shutdown.borrow() || shutdown.has_changed().is_err() {
            return;
        }
        if shutdown.changed().await.is_err() {
            return;
        }
    }
}
#[cfg(test)]
mod tests {
    use super::wait_stop;
    use std::time::Duration;
    #[tokio::test]
    async fn false_watch_updates_do_not_stop_the_host() {
        let (sender, mut receiver) = tokio::sync::watch::channel(false);
        assert!(sender.send(false).is_ok());
        assert!(
            tokio::time::timeout(Duration::from_millis(20), wait_stop(&mut receiver))
                .await
                .is_err()
        );
        assert!(sender.send(true).is_ok());
        assert!(
            tokio::time::timeout(Duration::from_millis(100), wait_stop(&mut receiver))
                .await
                .is_ok()
        );
    }
}
