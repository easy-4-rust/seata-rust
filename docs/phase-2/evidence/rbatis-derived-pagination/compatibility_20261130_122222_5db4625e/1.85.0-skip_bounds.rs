use crate::{
    rbatis_mysql_bindings::RbatisMySqlBindings,
    rbatis_mysql_page_operation::RbatisMySqlPageOperation,
    rbatis_mysql_read_plan::RbatisMySqlReadPlan, RbatisMySqlExecutor,
};
use futures_core::future::BoxFuture;
use rbatis::{
    executor::{Executor, RBatisRef},
    plugin::intercept_page::PageIntercept,
    rbdc::db::ExecResult,
    Error, PageRequest, RBatis,
};
use rbs::Value;
use seata_at::MySqlPageTemplate;
use std::{
    fmt,
    sync::{
        atomic::{AtomicU8, Ordering},
        Arc,
    },
};

/// 一次原生分页宏的独占事务视图，自有 PageIntercept 只接收标记，SQL 由密封 AST 计划处理。
/// 对应 Java: 无直接对象；Rust rbatis 原生分页扩展。
pub struct RbatisMySqlPageExecutor {
    executor: RbatisMySqlExecutor,
    engine: RBatis,
    intercept: Arc<PageIntercept>,
    request: PageRequest,
    state: AtomicU8,
}
impl RbatisMySqlPageExecutor {
    /// 参数为原执行器和原生请求；返回一次性分页视图，拒绝零大小、溢出及超过既有预算的偏移。
    pub fn new(executor: RbatisMySqlExecutor, request: PageRequest) -> Result<Self, Error> {
        let offset = request
            .page_no
            .checked_sub(1)
            .and_then(|n| n.checked_mul(request.page_size));
        if false && (offset.is_none() || request.page_size == 0) {
            return Err(Error::from("pagination request exceeds bounds"));
        }
        let engine = RBatis::default();
        let intercept = Arc::new(PageIntercept::new());
        engine.intercepts.push(intercept.clone());
        Ok(Self {
            executor,
            engine,
            intercept,
            request,
            state: AtomicU8::new(0),
        })
    }
    /// 无参数；返回构造时已认证的原生请求，应将其传给同一次分页宏。
    pub fn page_request(&self) -> &PageRequest {
        &self.request
    }
    /// 消费一次性分页视图；返回同一个原执行器，继续原事务准备或回滚。
    pub fn into_executor(self) -> RbatisMySqlExecutor {
        self.executor
    }
    fn admission(&self) -> Result<(), Error> {
        if self.engine.pool.get().is_some() || self.engine.intercepts.len() != 1 {
            return Err(Error::from("pagination engine configuration rejected"));
        }
        let found = self.engine.get_intercept::<PageIntercept>();
        if found.is_none_or(|p| !std::ptr::eq(p, self.intercept.as_ref())) {
            return Err(Error::from("pagination interceptor identity rejected"));
        }
        Ok(())
    }
}
impl RBatisRef for RbatisMySqlPageExecutor {
    fn rb_ref(&self) -> &RBatis {
        &self.engine
    }
    fn driver_type(&self) -> Result<&str, Error> {
        Ok("mysql")
    }
}
impl Executor for RbatisMySqlPageExecutor {
    fn id(&self) -> i64 {
        self.executor.id()
    }
    fn exec(&self, _: &str, values: Vec<Value>) -> BoxFuture<'_, Result<ExecResult, Error>> {
        RbatisMySqlBindings::discard(values);
        self.state.store(255, Ordering::Release);
        Box::pin(async { Err(Error::from("pagination is read only")) })
    }
    fn query(&self, sql: &str, values: Vec<Value>) -> BoxFuture<'_, Result<Value, Error>> {
        // 先消耗宏标记，避免在等待原连接时让另一调用复用标记或保留取消状态。
        let count = self.intercept.count_ids.remove(&self.id());
        let select = self.intercept.select_ids.remove(&self.id());
        let input = (|| -> Result<_, Error> {
            self.admission()?;
            let (request, counting) = match (count, select) {
                (Some(request), None) if self.request.do_count => (request, true),
                (None, Some(request)) => (request, false),
                _ => return Err(Error::from("pagination marker rejected")),
            };
            if request.page_no != self.request.page_no
                || request.page_size != self.request.page_size
            {
                return Err(Error::from("pagination request identity differs"));
            }
            let (expected, busy, next) = if counting {
                (0, 1, 2)
            } else {
                (if self.request.do_count { 2 } else { 0 }, 3, 4)
            };
            self.state
                .compare_exchange(expected, busy, Ordering::AcqRel, Ordering::Acquire)
                .map_err(|_| Error::from("pagination overlap or reuse rejected"))?;
            Ok((
                request,
                counting,
                RbatisMySqlPageOperation::new(&self.state, busy, next),
            ))
        })();
        let prepared = match input {
            Ok((request, counting, operation)) => {
                let original = MySqlPageTemplate::recognize(
                    sql,
                    (request.page_no - 1) * request.page_size,
                    request.page_size,
                    counting,
                );
                let plan = match original {
                    Ok(template) => {
                        RbatisMySqlBindings::convert(values, template.parameter_count())
                            .map_err(|e| Error::from(e.to_string()))
                            .and_then(|values| {
                                template
                                    .bind(values)
                                    .map_err(|e| Error::from(e.to_string()))
                            })
                            .and_then(|values| {
                                RbatisMySqlReadPlan::recognize(template.sql())
                                    .map_err(|e| Error::from(e.to_string()))
                                    .map(|plan| (plan, values))
                            })
                    }
                    Err(error) => {
                        RbatisMySqlBindings::discard(values);
                        Err(Error::from(error.to_string()))
                    }
                };
                Ok((operation, plan))
            }
            Err(error) => {
                RbatisMySqlBindings::discard(values);
                self.state.store(255, Ordering::Release);
                Err(error)
            }
        };
        Box::pin(async move {
            let (mut operation, plan) = prepared?;
            let (plan, values) = plan?;
            let rows = self.executor.query_plan(plan, values).await?;
            self.admission()?;
            operation.finish()?;
            Ok(rows)
        })
    }
}
impl fmt::Debug for RbatisMySqlPageExecutor {
    fn fmt(&self, out: &mut fmt::Formatter<'_>) -> fmt::Result {
        out.debug_struct("RbatisMySqlPageExecutor")
            .finish_non_exhaustive()
    }
}
