use super::global_session::transaction_id;
use crate::StoreError;
use seata_protocol::GlobalStatus;

/// 显式条件交集与有界分页，避免带条件查询退化成全部会话。
/// 对应 Java: org.apache.seata.server.session.SessionCondition；Rust 统一不同 Java 后端的组合规则。
#[derive(Clone)]
pub struct SessionCondition {
    pub(crate) xid: Option<String>,
    pub(crate) transaction_id: Option<i64>,
    pub(crate) statuses: Option<Vec<GlobalStatus>>,
    pub(crate) before: Option<i64>,
    pub(crate) after: Option<(i64, i64)>,
    pub(crate) limit: u32,
}
impl SessionCondition {
    /// 参数为 1–1024 的最大返回行数；返回尚未附加条件的有界查询。
    pub fn new(limit: u32) -> Result<Self, StoreError> {
        if !(1..=1024).contains(&limit) {
            return Err(StoreError::Invalid);
        }
        Ok(Self {
            xid: None,
            transaction_id: None,
            statuses: None,
            before: None,
            after: None,
            limit,
        })
    }
    /// 参数为原 XID；返回加入精确身份条件的查询。
    pub fn with_xid(mut self, xid: String) -> Result<Self, StoreError> {
        transaction_id(&xid)?;
        self.xid = Some(xid);
        Ok(self)
    }
    /// 参数为正事务 ID；返回加入精确 ID 条件的查询。
    pub fn with_transaction_id(mut self, id: i64) -> Result<Self, StoreError> {
        if id <= 0 {
            return Err(StoreError::Invalid);
        }
        self.transaction_id = Some(id);
        Ok(self)
    }
    /// 参数为允许状态集合；空集合明确表示零匹配，不表示取消过滤。
    pub fn with_statuses(mut self, statuses: Vec<GlobalStatus>) -> Self {
        let mut seen = [false; 21];
        self.statuses = Some(
            statuses
                .into_iter()
                .filter(|v| {
                    let slot = &mut seen[usize::from(v.to_java_v1())];
                    let fresh = !*slot;
                    *slot = true;
                    fresh
                })
                .collect(),
        );
        self
    }
    /// 参数为当前毫秒时间与正存活阈值；返回严格超龄条件，边界相等不匹配。
    pub fn older_than(
        mut self,
        now_ms: i64,
        over_time_alive_mills: i64,
    ) -> Result<Self, StoreError> {
        if over_time_alive_mills <= 0 {
            return Err(StoreError::Invalid);
        }
        self.before = Some(
            now_ms
                .checked_sub(over_time_alive_mills)
                .filter(|v| *v >= 0)
                .ok_or(StoreError::Invalid)?,
        );
        Ok(self)
    }
    /// 参数为上一页末行的开始时间与事务 ID；返回稳定排序下的排他游标。
    pub fn after(mut self, begin_time: i64, transaction_id: i64) -> Result<Self, StoreError> {
        if begin_time < 0 || transaction_id <= 0 {
            return Err(StoreError::Invalid);
        }
        self.after = Some((begin_time, transaction_id));
        Ok(self)
    }
}

impl std::fmt::Debug for SessionCondition {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("SessionCondition")
            .field("limit", &self.limit)
            .field("has_xid", &self.xid.is_some())
            .finish_non_exhaustive()
    }
}
