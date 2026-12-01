use super::session_storable::{integer, object, optional, required, text, SessionStorable};
use crate::StoreError;
use seata_protocol::GlobalStatus;
use serde::{Deserialize, Serialize, Serializer};
use serde_json::Value;

/// TC 全局会话的持久化字段；不携带 Java 进程内锁和监听器。
/// 对应 Java: org.apache.seata.server.session.GlobalSession。
#[derive(Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(try_from = "Value")]
pub struct GlobalSession {
    xid: String,
    transaction_id: i64,
    #[serde(serialize_with = "status_code")]
    status: GlobalStatus,
    timeout: i32,
    begin_time: i64,
    application_id: Option<String>,
    transaction_service_group: Option<String>,
    transaction_name: Option<String>,
    application_data: Option<String>,
}
fn status_code<S: Serializer>(value: &GlobalStatus, serializer: S) -> Result<S::Ok, S::Error> {
    serializer.serialize_u8(value.to_java_v1())
}

/// 参数为原 XID；返回有效地址、端口及长度约束下的正事务 ID。
pub(crate) fn transaction_id(xid: &str) -> Result<i64, StoreError> {
    if xid.len() > 128 || xid.chars().any(|c| c.is_control() || c.is_whitespace()) {
        return Err(StoreError::Invalid);
    }
    let (address, id) = xid.rsplit_once(':').ok_or(StoreError::Invalid)?;
    let (host, port) = address.rsplit_once(':').ok_or(StoreError::Invalid)?;
    if host.is_empty() || port.parse::<u16>().ok().filter(|v| *v > 0).is_none() {
        return Err(StoreError::Invalid);
    }
    id.parse::<i64>()
        .ok()
        .filter(|v| *v > 0)
        .ok_or(StoreError::Invalid)
}
impl GlobalSession {
    /// 参数为原 XID/事务 ID、协议状态、毫秒超时和开始时间；返回已校验会话。
    pub fn new(
        xid: String,
        transaction_id: i64,
        status: GlobalStatus,
        timeout: i32,
        begin_time: i64,
    ) -> Result<Self, StoreError> {
        let value = Self {
            xid,
            transaction_id,
            status,
            timeout,
            begin_time,
            application_id: None,
            transaction_service_group: None,
            transaction_name: None,
            application_data: None,
        };
        value.validate()?;
        Ok(value)
    }
    /// 参数为 Java 四个 nullable 应用字段；返回保留 NULL/空串差异的同一会话。
    pub fn with_application(
        mut self,
        application_id: Option<String>,
        transaction_service_group: Option<String>,
        transaction_name: Option<String>,
        application_data: Option<String>,
    ) -> Result<Self, StoreError> {
        self.application_id = application_id;
        self.transaction_service_group = transaction_service_group;
        self.transaction_name = transaction_name;
        self.application_data = application_data;
        self.validate()?;
        Ok(self)
    }
    /// 无参数；返回原始 XID。
    pub fn xid(&self) -> &str {
        &self.xid
    }
    /// 无参数；返回原全局事务 ID。
    pub fn transaction_id(&self) -> i64 {
        self.transaction_id
    }
    /// 无参数；返回原协议状态，不从缺失记录推断结果。
    pub fn status(&self) -> GlobalStatus {
        self.status
    }
    /// 参数为目标协议状态；返回保留全部原身份和 nullable 字段的新会话。
    pub fn with_status(mut self, status: GlobalStatus) -> Self {
        self.status = status;
        self
    }
    /// 无参数；返回毫秒超时。
    pub fn timeout(&self) -> i32 {
        self.timeout
    }
    /// 无参数；返回毫秒开始时间。
    pub fn begin_time(&self) -> i64 {
        self.begin_time
    }
    /// 无参数；返回原 nullable 发起应用，用于服务端结束权限校验。
    pub fn application_id(&self) -> Option<&str> {
        self.application_id.as_deref()
    }
    /// 无参数；返回原 nullable 服务组，不推断默认组。
    pub fn transaction_service_group(&self) -> Option<&str> {
        self.transaction_service_group.as_deref()
    }
    /// 参数为待更新会话；返回不可变身份及登记参数是否一致。
    pub(crate) fn same_identity(&self, other: &Self) -> bool {
        self.xid == other.xid
            && self.transaction_id == other.transaction_id
            && self.timeout == other.timeout
            && self.begin_time == other.begin_time
            && self.application_id == other.application_id
            && self.transaction_service_group == other.transaction_service_group
            && self.transaction_name == other.transaction_name
    }
}
impl SessionStorable for GlobalSession {
    fn validate(&self) -> Result<(), StoreError> {
        if transaction_id(&self.xid)? != self.transaction_id
            || self.timeout < 0
            || self.begin_time < 0
        {
            return Err(StoreError::Invalid);
        }
        text(&self.application_id, 32)?;
        text(&self.transaction_service_group, 32)?;
        text(&self.transaction_name, 128)?;
        text(&self.application_data, 2000)
    }
}
impl TryFrom<Value> for GlobalSession {
    type Error = StoreError;
    fn try_from(value: Value) -> Result<Self, Self::Error> {
        let mut v = object(value)?;
        let xid = required(&mut v, "xid")?;
        let id = integer(&mut v, "transaction_id")?;
        let code = u8::try_from(integer(&mut v, "status")?).map_err(|_| StoreError::Invalid)?;
        let status = GlobalStatus::from_java_v1(code).map_err(|_| StoreError::Invalid)?;
        let timeout =
            i32::try_from(integer(&mut v, "timeout")?).map_err(|_| StoreError::Invalid)?;
        let begin = integer(&mut v, "begin_time")?;
        let result = Self::new(xid, id, status, timeout, begin)?.with_application(
            optional(&mut v, "application_id")?,
            optional(&mut v, "transaction_service_group")?,
            optional(&mut v, "transaction_name")?,
            optional(&mut v, "application_data")?,
        )?;
        if !v.is_empty() {
            return Err(StoreError::Invalid);
        }
        Ok(result)
    }
}

impl std::fmt::Debug for GlobalSession {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("GlobalSession")
            .field("transaction_id", &self.transaction_id)
            .field("status", &self.status)
            .finish_non_exhaustive()
    }
}
