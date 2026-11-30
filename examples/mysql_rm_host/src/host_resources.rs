use crate::{HostError, HostTransactionMode};
use seata_at::MySqlJdbcProfile;
use seata_db_mysql::{DbError, MySqlDataSource, MySqlDataSourceManager};
use seata_rm::BranchResource;
use std::sync::Arc;

/// 启动拥有的资源构造方案；TCC 必须显式交付业务对象，不从配置猜测实现。
/// 对应 Java: 资源管理器容器的初始化职责；Rust 宿主的模式隔离扩展。
pub(crate) enum HostResources {
    Default,
    #[cfg(feature = "tcc")]
    Tcc(Vec<crate::HostTccAction>),
}
impl HostResources {
    /// 参数为静态模式；检查完整动作集合并返回是否要求动态上下文，整个过程零 I/O。
    pub(crate) fn validate(&self, mode: HostTransactionMode) -> Result<Option<bool>, HostError> {
        match self {
            Self::Default if mode != HostTransactionMode::Tcc => Ok(None),
            Self::Default => Err(HostError::config("tcc_actions_required")),
            #[cfg(feature = "tcc")]
            Self::Tcc(actions) => {
                if mode != HostTransactionMode::Tcc {
                    return Err(HostError::config("transaction_mode"));
                }
                if actions.is_empty() || actions.len() > 16 {
                    return Err(HostError::config("tcc_actions"));
                }
                let mut names = std::collections::BTreeSet::new();
                for action in actions {
                    if !names.insert(&action.name) {
                        return Err(HostError::config("tcc_action_duplicate"));
                    }
                }
                Ok(Some(actions.iter().any(|action| action.context_reporting)))
            }
        }
    }
    /// 无参数；返回已验证方案需要的资源容量，不申请注册或业务权限。
    pub(crate) fn capacity(&self) -> usize {
        match self {
            Self::Default => 1,
            #[cfg(feature = "tcc")]
            Self::Tcc(actions) => actions.len(),
        }
    }
    /// 消耗完整方案并接收原数据源/模式/AT 配置；只构造正式资源，不调用业务方法。
    pub(crate) fn build(
        self,
        source: &MySqlDataSource,
        mode: HostTransactionMode,
        profile: Option<MySqlJdbcProfile>,
    ) -> Result<Vec<Arc<dyn BranchResource>>, DbError> {
        match self {
            Self::Default => {
                let resource: Arc<dyn BranchResource> = match mode {
                    HostTransactionMode::At => Arc::new(MySqlDataSourceManager::new(
                        source.clone(),
                        profile.ok_or(DbError::Invalid {
                            reason: "AT host requires JDBC profile",
                        })?,
                    )?),
                    HostTransactionMode::Xa => {
                        #[cfg(feature = "xa")]
                        {
                            Arc::new(seata_db_mysql::MySqlXaResourceManager::new(source.clone())?)
                        }
                        #[cfg(not(feature = "xa"))]
                        {
                            return Err(DbError::Unsupported {
                                feature: "XA host feature disabled",
                            });
                        }
                    }
                    HostTransactionMode::Tcc => {
                        return Err(DbError::Invalid {
                            reason: "TCC business bindings required",
                        })
                    }
                };
                Ok(vec![resource])
            }
            #[cfg(feature = "tcc")]
            Self::Tcc(actions) => actions
                .into_iter()
                .map(|action| {
                    let manager = seata_db_mysql::MySqlTccResourceManager::new(
                        source.clone(),
                        action.name,
                        action.action,
                    )?;
                    let manager = if action.context_reporting {
                        manager.with_context_reporting()
                    } else {
                        manager
                    };
                    Ok(Arc::new(manager) as Arc<dyn BranchResource>)
                })
                .collect(),
        }
    }
}
