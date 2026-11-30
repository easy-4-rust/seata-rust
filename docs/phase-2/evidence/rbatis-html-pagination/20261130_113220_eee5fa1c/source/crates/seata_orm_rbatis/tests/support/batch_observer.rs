//! 只转发实际 Executor，记录原调用和原回执，不制造数据库响应。
use futures_core::future::BoxFuture;
use rbatis::{
    executor::{Executor, RBatisRef},
    rbdc::db::ExecResult,
    Error, RBatis,
};
use rbs::Value;
use seata_orm_rbatis::RbatisMySqlExecutor;
use std::sync::Mutex;

pub struct BatchObserver {
    inner: RbatisMySqlExecutor,
    calls: Mutex<Vec<serde_json::Value>>,
}
impl BatchObserver {
    pub fn new(inner: RbatisMySqlExecutor) -> Self {
        Self {
            inner,
            calls: Mutex::new(Vec::new()),
        }
    }
    pub fn calls(&self) -> Vec<serde_json::Value> {
        self.calls.lock().unwrap().clone()
    }
    pub fn into_inner(self) -> RbatisMySqlExecutor {
        self.inner
    }
}
impl RBatisRef for BatchObserver {
    fn rb_ref(&self) -> &RBatis {
        self.inner.rb_ref()
    }
    fn driver_type(&self) -> Result<&str, Error> {
        self.inner.driver_type()
    }
}
impl Executor for BatchObserver {
    fn id(&self) -> i64 {
        self.inner.id()
    }
    fn exec(&self, sql: &str, args: Vec<Value>) -> BoxFuture<'_, Result<ExecResult, Error>> {
        let arguments = args.len();
        let future = self.inner.exec(sql, args);
        let sql = sql.to_owned();
        let parameters = seata_at::SqlRecognizerFactory::recognize(&sql)
            .unwrap()
            .parameter_count();
        assert_eq!(parameters, arguments);
        Box::pin(async move {
            let result = future.await;
            let value = match &result {
                Ok(reply) => {
                    serde_json::json!({"sql":sql,"arguments":arguments,"parameters":parameters,"ok":true,"rows":reply.rows_affected,"last_insert_id":reply.last_insert_id.as_u64().unwrap()})
                }
                Err(_) => {
                    serde_json::json!({"sql":sql,"arguments":arguments,"parameters":parameters,"ok":false})
                }
            };
            self.calls.lock().unwrap().push(value);
            result
        })
    }
    fn query(&self, sql: &str, args: Vec<Value>) -> BoxFuture<'_, Result<Value, Error>> {
        self.inner.query(sql, args)
    }
}
