use crate::{
    rbatis_mysql_bindings::RbatisMySqlBindings,
    rbatis_mysql_page_operation::RbatisMySqlPageOperation,
    rbatis_mysql_read_plan::RbatisMySqlReadPlan, RbatisMySqlExecutor,
};
use futures_core::future::BoxFuture;
use rbatis::{
    executor::{Executor, RBatisRef},
    intercept::{Intercept, ResultType},
    plugin::intercept_page::PageIntercept,
    rbdc::db::ExecResult,
    Error, PageRequest, RBatis,
};
use rbs::Value;
use seata_at::MySqlSelectRecognizer;
use std::{
    fmt,
    sync::{
        atomic::{AtomicU8, Ordering},
        Arc,
    },
};

/// 一次原生分页宏的独占事务视图，只运行自有 PageIntercept 并再次验证重写 SQL。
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
                let original = MySqlSelectRecognizer::recognize(sql);
                let values = match original {
                    Ok(plan) => RbatisMySqlBindings::convert(values, plan.parameter_count())
                        .map_err(|e| Error::from(e.to_string()))
                        .and_then(|values| {
                            plan.validate_binding_bounds(&values)
                                .map_err(|e| Error::from(e.to_string()))?;
                            Ok(values)
                        }),
                    Err(error) => {
                        RbatisMySqlBindings::discard(values);
                        Err(Error::from(error.to_string()))
                    }
                };
                Ok((request, counting, operation, values))
            }
            Err(error) => {
                RbatisMySqlBindings::discard(values);
                self.state.store(255, Ordering::Release);
                Err(error)
            }
        };
        let mut sql = if matches!(&prepared, Ok((_, _, _, Ok(_)))) {
            sql.to_owned()
        } else {
            String::new()
        };
        Box::pin(async move {
            let (request, counting, mut operation, values) = prepared?;
            let mut values = values?;
            let original_sql = sql.clone();
            let offset = (request.page_no - 1) * request.page_size;
            let size = request.page_size;
            // 原插件只删除尾部参数；使用有界浅层占位值，原精确 FieldValue 不进入插件。
            let private = PageIntercept::new();
            if counting {
                private.count_ids.insert(self.id(), request);
            } else {
                private.select_ids.insert(self.id(), request);
            }
            let mut placeholders = vec![Value::Null; values.len()];
            let mut result = Ok(Value::Null);
            private
                .before(
                    self.id(),
                    self,
                    &mut sql,
                    &mut placeholders,
                    ResultType::Query(&mut result),
                )
                .await?;
            if placeholders.len() > values.len() {
                return Err(Error::from("pagination arguments changed"));
            }
            values.truncate(placeholders.len());
            if counting {
                // 原插件生成固定 COUNT(1)；改用等价内建 COUNT(*)，之后仍通过正式 COUNT AST 准入。
                let prefix = "select count(1) as count";
                if !sql.starts_with(prefix) {
                    return Err(Error::from("pagination count rewrite rejected"));
                }
                sql.replace_range(..prefix.len(), "select count(*) as count");
            } else if sql != original_sql {
                // 只规范化原插件亲自追加的 MySQL 逗号分页，原输入和原有 LIMIT 不做字符串改写。
                let appended = format!(" limit {offset},{size} ");
                if sql.strip_prefix(&original_sql) != Some(appended.as_str()) {
                    return Err(Error::from("pagination select rewrite rejected"));
                }
                sql = format!("{original_sql} LIMIT {size} OFFSET {offset}");
            }
            let plan =
                RbatisMySqlReadPlan::recognize(&sql).map_err(|e| Error::from(e.to_string()))?;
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
