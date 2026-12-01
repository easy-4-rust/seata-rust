//! 独立 Rust TC 的持久会话、行锁、恢复、调度及 RM 通道核心；完整网络协调器另行实现。
//! 对应 Java: org.apache.seata.server 的会话及事务存储职责。
mod channel;
mod lock;
mod recovery;
mod schedule;
mod service;
mod session;
mod store;
mod store_error;
pub use channel::{ChannelRegistryError, RmChannelKey, RmChannelRegistry};
pub use lock::LockManager;
pub use recovery::{
    BranchCallError, BranchInvoker, NativeBranchInvoker, RecoveryDirection, RecoveryEngine,
    RecoveryError, RecoveryOutcome,
};
pub use schedule::{RetryPolicy, RetryScheduler, RetryTask, ScheduledResult, TimeoutManager};
pub use service::{
    TcAccessPolicy, TcCredential, TcIdGenerator, TcRole, TcServer, TcServerConfig, TcServiceError,
};
pub use session::{BranchSession, GlobalSession, SessionCondition};
pub use store::{MySqlTransactionStore, StoreCommand, TransactionStore};
pub use store_error::StoreError;

#[cfg(feature = "tls")]
pub use service::TcTlsConfig;

#[cfg(feature = "tls")]
mod host;
#[cfg(feature = "tls")]
pub use host::{TcHost, TcHostError, TcProcessControl};
