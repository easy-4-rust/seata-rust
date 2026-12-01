use super::global_session::transaction_id;
use super::session_storable::{integer, object, optional, required, text, SessionStorable};
use crate::StoreError;
use seata_protocol::{BranchStatus, BranchType};
use serde::{Deserialize, Serialize, Serializer};
use serde_json::Value;

/// TC 分支会话与原注册身份；业务上下文可随报告更新，身份不可换绑。
/// 对应 Java: org.apache.seata.server.session.BranchSession。
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(try_from = "Value")]
pub struct BranchSession {
    xid: String,
    transaction_id: i64,
    branch_id: i64,
    #[serde(serialize_with = "type_code")]
    branch_type: BranchType,
    #[serde(serialize_with = "status_code")]
    status: BranchStatus,
    resource_group_id: Option<String>,
    resource_id: Option<String>,
    lock_key: Option<String>,
    client_id: Option<String>,
    application_data: Option<String>,
}
fn type_code<S: Serializer>(v: &BranchType, s: S) -> Result<S::Ok, S::Error> {
    s.serialize_u8(v.to_java_v1())
}
fn status_code<S: Serializer>(v: &BranchStatus, s: S) -> Result<S::Ok, S::Error> {
    s.serialize_u8(v.to_java_v1())
}
impl BranchSession {
    /// 参数为原 XID/事务 ID/分支 ID、类型与状态；返回完整校验后的会话。
    pub fn new(
        xid: String,
        transaction_id: i64,
        branch_id: i64,
        branch_type: BranchType,
        status: BranchStatus,
    ) -> Result<Self, StoreError> {
        let v = Self {
            xid,
            transaction_id,
            branch_id,
            branch_type,
            status,
            resource_group_id: None,
            resource_id: None,
            lock_key: None,
            client_id: None,
            application_data: None,
        };
        v.validate()?;
        Ok(v)
    }
    /// 参数为五个 Java nullable 上下文字段；返回保留空串/NULL 的会话。
    pub fn with_context(
        mut self,
        resource_group_id: Option<String>,
        resource_id: Option<String>,
        lock_key: Option<String>,
        client_id: Option<String>,
        application_data: Option<String>,
    ) -> Result<Self, StoreError> {
        self.resource_group_id = resource_group_id;
        self.resource_id = resource_id;
        self.lock_key = lock_key;
        self.client_id = client_id;
        self.application_data = application_data;
        self.validate()?;
        Ok(self)
    }
    /// 无参数；返回原全局身份。
    pub fn xid(&self) -> &str {
        &self.xid
    }
    /// 无参数；返回原全局事务 ID。
    pub fn transaction_id(&self) -> i64 {
        self.transaction_id
    }
    /// 无参数；返回原分支 ID。
    pub fn branch_id(&self) -> i64 {
        self.branch_id
    }
    /// 无参数；返回原分支类型，以决定是否参与 AT 全局行锁。
    pub fn branch_type(&self) -> BranchType {
        self.branch_type
    }
    /// 无参数；返回原持久分支状态。
    pub fn status(&self) -> BranchStatus {
        self.status
    }
    /// 参数为目标协议状态；返回保持原身份、路由和上下文的同一分支。
    pub fn with_status(mut self, status: BranchStatus) -> Self {
        self.status = status;
        self
    }
    /// 无参数；返回 nullable 原客户端路由身份。
    pub fn client_id(&self) -> Option<&str> {
        self.client_id.as_deref()
    }
    /// 无参数；返回 nullable 原应用上下文，不重建或解析业务内容。
    pub fn application_data(&self) -> Option<&str> {
        self.application_data.as_deref()
    }
    /// 参数为报告中的原 nullable 应用数据；返回只更新上下文的已校验分支。
    pub fn with_application_data(
        mut self,
        application_data: Option<String>,
    ) -> Result<Self, StoreError> {
        self.application_data = application_data;
        self.validate()?;
        Ok(self)
    }
    /// 无参数；返回原 nullable 资源 ID，不转换空串或 NULL。
    pub fn resource_id(&self) -> Option<&str> {
        self.resource_id.as_deref()
    }
    /// 无参数；返回原 nullable Java 锁键。
    pub fn lock_key(&self) -> Option<&str> {
        self.lock_key.as_deref()
    }
    /// 参数为待更新分支；返回原全局归属、资源及登记身份是否一致。
    pub(crate) fn same_identity(&self, other: &Self) -> bool {
        self.xid == other.xid
            && self.transaction_id == other.transaction_id
            && self.branch_id == other.branch_id
            && self.branch_type == other.branch_type
            && self.resource_group_id == other.resource_group_id
            && self.resource_id == other.resource_id
            && self.lock_key == other.lock_key
            && self.client_id == other.client_id
    }
}
impl SessionStorable for BranchSession {
    fn validate(&self) -> Result<(), StoreError> {
        if transaction_id(&self.xid)? != self.transaction_id || self.branch_id <= 0 {
            return Err(StoreError::Invalid);
        }
        text(&self.resource_group_id, 32)?;
        text(&self.resource_id, 256)?;
        text(&self.lock_key, 4096)?;
        text(&self.client_id, 64)?;
        text(&self.application_data, 2000)
    }
}
impl TryFrom<Value> for BranchSession {
    type Error = StoreError;
    fn try_from(value: Value) -> Result<Self, Self::Error> {
        let mut v = object(value)?;
        let xid = required(&mut v, "xid")?;
        let id = integer(&mut v, "transaction_id")?;
        let branch = integer(&mut v, "branch_id")?;
        let ty = u8::try_from(integer(&mut v, "branch_type")?).map_err(|_| StoreError::Invalid)?;
        let status = u8::try_from(integer(&mut v, "status")?).map_err(|_| StoreError::Invalid)?;
        let result = Self::new(
            xid,
            id,
            branch,
            BranchType::from_java_v1(ty).map_err(|_| StoreError::Invalid)?,
            BranchStatus::from_java_v1(status).map_err(|_| StoreError::Invalid)?,
        )?
        .with_context(
            optional(&mut v, "resource_group_id")?,
            optional(&mut v, "resource_id")?,
            optional(&mut v, "lock_key")?,
            optional(&mut v, "client_id")?,
            optional(&mut v, "application_data")?,
        )?;
        if !v.is_empty() {
            return Err(StoreError::Invalid);
        }
        Ok(result)
    }
}

impl std::fmt::Debug for BranchSession {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("BranchSession")
            .field("transaction_id", &self.transaction_id)
            .field("branch_id", &self.branch_id)
            .field("status", &self.status)
            .finish_non_exhaustive()
    }
}
