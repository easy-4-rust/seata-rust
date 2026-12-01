use crate::{
    BranchCallError, BranchInvoker, BranchSession, ChannelRegistryError, NativeBranchInvoker,
    RecoveryDirection, RmChannelKey,
};
use seata_protocol::BranchStatus;
use seata_transport::{ConnectionGeneration, ConnectionHandle};
use std::{
    collections::HashMap,
    sync::{Arc, RwLock},
    time::Duration,
};

/// 有界 RM 连接目录及原身份回调调用器；只保存句柄，不取得 socket 所有权或认证权限。
/// 对应 Java: org.apache.seata.core.rpc.netty.ChannelManager 的 RM 通道管理/查找职责。
#[derive(Clone)]
pub struct RmChannelRegistry {
    channels: Arc<RwLock<HashMap<RmChannelKey, ConnectionHandle>>>,
    maximum: usize,
    timeout: Duration,
}
impl RmChannelRegistry {
    /// 参数为最大路由条数和正调用期限；返回空目录，不建立连接或授予任何身份。
    pub fn new(maximum: usize, timeout: Duration) -> Result<Self, ChannelRegistryError> {
        if !(1..=4096).contains(&maximum)
            || timeout.is_zero()
            || std::time::Instant::now().checked_add(timeout).is_none()
        {
            return Err(ChannelRegistryError::Invalid);
        }
        Ok(Self {
            channels: Arc::new(RwLock::new(HashMap::new())),
            maximum,
            timeout,
        })
    }
    /// 参数为原路由、期望旧代际和已验证连接；首次登记用 None，替换须匹配旧代际，同代际登记幂等。
    /// 宿主必须先确认注册角色、身份与资源；本方法不把任意 socket 认证为 RM。
    pub fn replace(
        &self,
        key: RmChannelKey,
        expected: Option<ConnectionGeneration>,
        connection: ConnectionHandle,
    ) -> Result<(), ChannelRegistryError> {
        if connection.snapshot().closed {
            return Err(ChannelRegistryError::Closed);
        }
        let mut channels = self
            .channels
            .write()
            .map_err(|_| ChannelRegistryError::Unavailable)?;
        if let Some(current) = channels.get(&key) {
            if expected != Some(current.generation())
                && !(expected.is_none() && current.generation() == connection.generation())
            {
                return Err(ChannelRegistryError::GenerationConflict);
            }
        } else {
            if expected.is_some() {
                return Err(ChannelRegistryError::GenerationConflict);
            }
            if channels.len() >= self.maximum {
                return Err(ChannelRegistryError::Capacity);
            }
        }
        channels.insert(key, connection);
        Ok(())
    }
    /// 参数为原路由和其所有者代际；仅删除仍属于该代际的条目，旧清理返回 false。
    pub fn remove(
        &self,
        key: &RmChannelKey,
        generation: ConnectionGeneration,
    ) -> Result<bool, ChannelRegistryError> {
        let mut channels = self
            .channels
            .write()
            .map_err(|_| ChannelRegistryError::Unavailable)?;
        if channels
            .get(key)
            .is_some_and(|connection| connection.generation() == generation)
        {
            channels.remove(key);
            Ok(true)
        } else {
            Ok(false)
        }
    }
    /// 无参数；返回当前登记条数（包括等待宿主清理的已关闭句柄）。
    pub fn registered_channels(&self) -> Result<usize, ChannelRegistryError> {
        Ok(self
            .channels
            .read()
            .map_err(|_| ChannelRegistryError::Unavailable)?
            .len())
    }
    /// 参数为已由请求服务认证的同一实例资源和新代际；在单一目录锁内原子完成授权替换。
    pub(crate) fn bind_authenticated(
        &self,
        keys: &[RmChannelKey],
        connection: ConnectionHandle,
    ) -> Result<(), ChannelRegistryError> {
        if connection.snapshot().closed {
            return Err(ChannelRegistryError::Closed);
        }
        let mut channels = self
            .channels
            .write()
            .map_err(|_| ChannelRegistryError::Unavailable)?;
        let added = keys
            .iter()
            .filter(|key| !channels.contains_key(*key))
            .count();
        if channels.len().saturating_add(added) > self.maximum {
            return Err(ChannelRegistryError::Capacity);
        }
        for key in keys {
            channels.insert(key.clone(), connection.clone());
        }
        Ok(())
    }
}
impl BranchInvoker for RmChannelRegistry {
    async fn invoke(
        &self,
        branch: &BranchSession,
        direction: RecoveryDirection,
    ) -> Result<BranchStatus, BranchCallError> {
        let key = RmChannelKey::new(
            branch
                .client_id()
                .ok_or(BranchCallError::IdentityMismatch)?
                .into(),
            branch
                .resource_id()
                .ok_or(BranchCallError::IdentityMismatch)?
                .into(),
            branch.branch_type(),
        )
        .map_err(|_| BranchCallError::IdentityMismatch)?;
        // 在短临界区克隆原代际句柄，网络调用始终在目录锁之外执行。
        let connection = self
            .channels
            .read()
            .map_err(|_| BranchCallError::Unavailable)?
            .get(&key)
            .cloned()
            .ok_or(BranchCallError::Unavailable)?;
        if connection.snapshot().closed {
            return Err(BranchCallError::Unavailable);
        }
        NativeBranchInvoker::new(
            connection,
            key.client_id().into(),
            key.resource_id().into(),
            key.branch_type(),
            self.timeout,
        )?
        .invoke(branch, direction)
        .await
    }
}
impl std::fmt::Debug for RmChannelRegistry {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("RmChannelRegistry")
            .field("registered_channels", &self.registered_channels().ok())
            .field("maximum", &self.maximum)
            .finish_non_exhaustive()
    }
}
