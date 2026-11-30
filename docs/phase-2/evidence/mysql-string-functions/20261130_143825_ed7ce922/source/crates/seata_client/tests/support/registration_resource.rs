#![allow(clippy::unwrap_used)]
use seata_protocol::BranchType;
use seata_rm::{BranchIdentity, BranchPhase, BranchResolution, BranchResource, RmError};
use seata_transport::ResourceKey;
use std::future::Future;
use std::pin::Pin;

/// 只用于验证资源修订登记；任何业务回调明确失败，不能冒充真实资源执行。
#[derive(Debug)]
pub struct RegistrationResource {
    key: ResourceKey,
}
impl RegistrationResource {
    pub fn new() -> Self {
        Self {
            key: ResourceKey::new(BranchType::At, "mysql://exact-resource".into()).unwrap(),
        }
    }
}
impl BranchResource for RegistrationResource {
    fn key(&self) -> &ResourceKey {
        &self.key
    }
    fn apply<'a>(
        &'a self,
        _identity: &'a BranchIdentity,
        _phase: BranchPhase,
    ) -> Pin<Box<dyn Future<Output = Result<BranchResolution, RmError>> + Send + 'a>> {
        Box::pin(async {
            Err(RmError::Unavailable {
                reason: "registration-only fixture rejects business actions",
            })
        })
    }
    fn recover<'a>(
        &'a self,
        _identity: &'a BranchIdentity,
        _phase: BranchPhase,
    ) -> Pin<Box<dyn Future<Output = Result<BranchResolution, RmError>> + Send + 'a>> {
        Box::pin(async {
            Err(RmError::Unavailable {
                reason: "registration-only fixture rejects business recovery",
            })
        })
    }
}
