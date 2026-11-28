//! 显式配置、角色选择及生命周期统一入口；各事务模式仍使用原引擎。
mod client_build_error;
#[cfg(feature = "config")]
mod client_callback_config;
#[cfg(feature = "config")]
mod client_config;
#[cfg(feature = "config")]
mod client_config_document;
#[cfg(feature = "config")]
mod client_config_error;
#[cfg(feature = "config")]
mod client_frame_config;
#[cfg(feature = "config")]
mod client_identity_config;
#[cfg(feature = "config")]
mod client_idle_config;
#[cfg(feature = "config")]
mod client_network_config;
mod client_readiness;
mod client_readiness_error;
mod client_readiness_sampler;
#[cfg(feature = "config")]
mod client_role_config;
mod client_shutdown_error;
#[cfg(feature = "config")]
mod client_transport_config;
mod client_transport_policy;
mod seata_client;

pub use client_build_error::ClientBuildError;
#[cfg(feature = "config")]
pub use client_config::{ClientConfig, ClientConfigBuilder};
#[cfg(feature = "config")]
pub use client_config_error::ClientConfigError;
pub use client_readiness::ClientReadiness;
pub use client_readiness_error::ClientReadinessError;
pub use client_readiness_sampler::ClientReadinessSampler;
pub use client_shutdown_error::ClientShutdownError;
pub use seata_client::{SeataClient, SeataClientBuilder};
