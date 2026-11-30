//! 仅供离线 SQL 分类使用；不参与真实数据库与原 TC 验收。
use futures_core::future::BoxFuture;
use rbatis::{
    executor::{Executor, RBatisRef},
    rbdc::db::ExecResult,
    Error, RBatis,
};
use rbs::Value;
use seata_orm_rbatis::RbatisMySqlStatement;
use std::sync::Mutex;
pub struct BatchCapture {
    engine: RBatis,
    plans: Mutex<Vec<RbatisMySqlStatement>>,
}
impl RBatisRef for BatchCapture {
    fn rb_ref(&self) -> &RBatis {
        &self.engine
    }
    fn driver_type(&self) -> Result<&str, Error> {
        Ok("mysql")
    }
}
impl Executor for BatchCapture {
    fn id(&self) -> i64 {
        1
    }
    fn exec(&self, sql: &str, args: Vec<Value>) -> BoxFuture<'_, Result<ExecResult, Error>> {
        let plan = RbatisMySqlStatement::from_sql(sql, args).unwrap();
        self.plans.lock().unwrap().push(plan);
        Box::pin(async {
            Ok(ExecResult {
                rows_affected: 1,
                last_insert_id: Value::U64(101),
            })
        })
    }
    fn query(&self, _: &str, _: Vec<Value>) -> BoxFuture<'_, Result<Value, Error>> {
        Box::pin(async {
            Err(Error::from(
                "classification fixture does not query a database",
            ))
        })
    }
}

impl BatchCapture {
    pub fn new() -> Self {
        Self {
            engine: RBatis::default(),
            plans: Mutex::new(Vec::new()),
        }
    }
    pub fn into_plans(self) -> Vec<RbatisMySqlStatement> {
        self.plans.into_inner().unwrap()
    }
}
