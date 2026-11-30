//! 实际 ConnectionTrait 调用观察器，不改写原 SQL 或原数据库返回。
use sea_orm::{ConnectionTrait, DbBackend, DbErr, ExecResult, QueryResult, Statement};
use seata_orm_seaorm::SeaOrmMySqlConnection;
use std::sync::Mutex;
pub struct BatchObserver<'a, 'transaction> {
    inner: &'a SeaOrmMySqlConnection<'transaction>,
    calls: Mutex<Vec<serde_json::Value>>,
}
impl<'a, 'transaction> BatchObserver<'a, 'transaction> {
    pub fn new(inner: &'a SeaOrmMySqlConnection<'transaction>) -> Self {
        Self {
            inner,
            calls: Mutex::new(Vec::new()),
        }
    }
    pub fn calls(&self) -> Vec<serde_json::Value> {
        self.calls.lock().unwrap().clone()
    }
}
#[async_trait::async_trait]
impl ConnectionTrait for BatchObserver<'_, '_> {
    fn get_database_backend(&self) -> DbBackend {
        self.inner.get_database_backend()
    }
    async fn execute(&self, statement: Statement) -> Result<ExecResult, DbErr> {
        let sql = statement.sql.clone();
        let arguments = statement.values.as_ref().map_or(0, |v| v.0.len());
        let parameters = seata_at::SqlRecognizerFactory::recognize(&sql)
            .unwrap()
            .parameter_count();
        assert_eq!(parameters, arguments);
        let outcome = self.inner.execute(statement).await;
        let entry = match &outcome {
            Ok(result) => {
                serde_json::json!({"sql":sql,"arguments":arguments,"parameters":parameters,"ok":true,"rows":result.rows_affected(),"last_insert_id":result.last_insert_id()})
            }
            Err(_) => {
                serde_json::json!({"sql":sql,"arguments":arguments,"parameters":parameters,"ok":false})
            }
        };
        self.calls.lock().unwrap().push(entry);
        outcome
    }
    async fn execute_unprepared(&self, sql: &str) -> Result<ExecResult, DbErr> {
        self.execute(Statement::from_string(DbBackend::MySql, sql))
            .await
    }
    async fn query_one(&self, statement: Statement) -> Result<Option<QueryResult>, DbErr> {
        self.inner.query_one(statement).await
    }
    async fn query_all(&self, statement: Statement) -> Result<Vec<QueryResult>, DbErr> {
        self.inner.query_all(statement).await
    }
}
