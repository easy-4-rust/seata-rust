use crate::{
    mysql_tcc_context_store::MySqlTccContextStore, mysql_tcc_fence_store::MySqlTccFenceStore,
    DbError, MySqlDataSource,
};
use sqlx::Transaction;
use tokio::time::{timeout_at, Instant};

/// TCC 部署元数据的独占只读探测，不取得业务动作或原分支的执行权限。
/// 对应 Java: TCCResource 初始化职责；Rust 正常宿主的显式部署检查扩展。
pub(crate) struct MySqlTccBindingProbe;
impl MySqlTccBindingProbe {
    /// 参数为原数据源及是否要求动态上下文表；返回完整绑定结果，整体受原操作期限约束。
    pub(crate) async fn verify(
        source: &MySqlDataSource,
        context_reporting: bool,
    ) -> Result<(), DbError> {
        let deadline = Instant::now() + source.operation_timeout();
        let result = timeout_at(deadline, async {
            let mut connection = source
                .control_pool()
                .acquire()
                .await
                .map_err(|e| DbError::acquisition("TCC deployment acquire", e))?;
            // 元数据锁等待、取消或错误均不能把半检查的会话交还给其他调用。
            connection.close_on_drop();
            let mut transaction = Transaction::begin(connection, None)
                .await
                .map_err(|e| DbError::driver("TCC deployment begin", e))?;
            let checked = async {
                MySqlTccFenceStore::validate(&mut transaction, source).await?;
                if context_reporting {
                    MySqlTccContextStore::validate(&mut transaction, source).await?;
                }
                Ok(())
            }
            .await;
            let rollback = transaction
                .rollback()
                .await
                .map_err(|e| DbError::driver("TCC deployment rollback", e));
            checked.and(rollback)
        })
        .await;
        if Instant::now() >= deadline {
            return Err(DbError::Deadline {
                operation: "TCC deployment binding",
            });
        }
        result.map_err(|_| DbError::Deadline {
            operation: "TCC deployment binding",
        })?
    }
}
