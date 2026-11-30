use std::borrow::Cow;
use std::fmt::{self, Debug, Formatter};

use futures_core::future::BoxFuture;
use futures_util::FutureExt;
pub(crate) use sqlx_core::connection::*;
pub(crate) use stream::{MySqlStream, Waiting};

use crate::common::StatementCache;
use crate::error::Error;
use crate::protocol::response::Status;
use crate::protocol::statement::StmtClose;
use crate::protocol::text::{Ping, Quit};
use crate::statement::MySqlStatementMetadata;
use crate::transaction::Transaction;
use crate::{MySql, MySqlConnectOptions};

mod auth;
mod establish;
mod executor;
mod stream;
mod tls;

const MAX_PACKET_SIZE: u32 = 1024;

/// A connection to a MySQL database.
pub struct MySqlConnection {
    pub(crate) inner: Box<MySqlConnectionInner>,
}

pub(crate) struct MySqlConnectionInner {
    // underlying TCP stream,
    // wrapped in a potentially TLS stream,
    // wrapped in a buffered stream
    pub(crate) stream: MySqlStream,

    // transaction status
    pub(crate) transaction_depth: usize,
    status_flags: Status,

    // cache by query string to the statement id and metadata
    cache_statement: StatementCache<(u32, MySqlStatementMetadata)>,

    log_settings: LogSettings,
    // 仅由自有连接显式开启；上游默认及不确定/活动关闭路径保留。
    peer_eof_close: bool,
}

impl MySqlConnection {
    /// 为当前物理会话启用正常空闲关闭的对端 EOF 策略；无参数、无返回值。
    /// 对应 Java: 无直接对象；Rust 自有池资源关闭扩展，不改变业务或未知提交分类。
    pub fn enable_peer_eof_close(&mut self) {
        self.inner.peer_eof_close = true;
    }

    /// 排空原结果、发送原 COM_QUIT 并等待对端 EOF 后关闭；拒绝驱动已知仍在事务中的连接。
    /// 无参数；返回关闭结果，不证明任何业务提交。对应 Java: Connection 关闭职责的 Rust 维护扩展。
    /// 本方法不设置额外期限；调用方必须沿用其绝对期限，取消 Future 不表示关闭成功。
    /// 原默认 close/close_hard 行为保留，不把任意网络错误视为正常 EOF。
    pub async fn close_with_peer_eof(mut self) -> Result<(), Error> {
        if self.in_transaction() || self.inner.transaction_depth != 0 {
            return Err(Error::protocol(
                "peer EOF close requires an idle connection",
            ));
        }
        // fetch_optional 可以在第一行后返回，保留原 EOF；排空时不发新查询、不重建会话。
        self.inner.stream.wait_until_ready().await?;
        self.inner.stream.send_packet(Quit).await?;
        // 要求读到零个应用字节的 EOF；read_buffered(1) 不可能将非空前缀当作完整 EOF。
        match self.inner.stream.read_buffered(1).await {
            Err(Error::Io(error)) if error.kind() == std::io::ErrorKind::UnexpectedEof => {
                // 对端已经关闭，不再写 TLS close_notify 或再发协议包。
                drop(self);
                Ok(())
            }
            Err(error) => Err(error),
            Ok(_) => Err(Error::protocol("unexpected data after COM_QUIT")),
        }
    }

    pub(crate) fn in_transaction(&self) -> bool {
        self.inner
            .status_flags
            .intersects(Status::SERVER_STATUS_IN_TRANS)
    }
}

impl Debug for MySqlConnection {
    fn fmt(&self, f: &mut Formatter<'_>) -> fmt::Result {
        f.debug_struct("MySqlConnection").finish()
    }
}

impl Connection for MySqlConnection {
    type Database = MySql;

    type Options = MySqlConnectOptions;

    fn close(mut self) -> BoxFuture<'static, Result<(), Error>> {
        if self.inner.peer_eof_close
            && !self.in_transaction()
            && self.inner.transaction_depth == 0
            && self.inner.stream.waiting.is_empty()
            && self.inner.stream.write_buffer().is_empty()
        {
            return Box::pin(self.close_with_peer_eof());
        }
        Box::pin(async move {
            self.inner.stream.send_packet(Quit).await?;
            self.inner.stream.shutdown().await?;

            Ok(())
        })
    }

    fn close_hard(mut self) -> BoxFuture<'static, Result<(), Error>> {
        Box::pin(async move {
            self.inner.stream.shutdown().await?;
            Ok(())
        })
    }

    fn ping(&mut self) -> BoxFuture<'_, Result<(), Error>> {
        Box::pin(async move {
            self.inner.stream.wait_until_ready().await?;
            self.inner.stream.send_packet(Ping).await?;
            self.inner.stream.recv_ok().await?;

            Ok(())
        })
    }

    #[doc(hidden)]
    fn flush(&mut self) -> BoxFuture<'_, Result<(), Error>> {
        self.inner.stream.wait_until_ready().boxed()
    }

    fn cached_statements_size(&self) -> usize {
        self.inner.cache_statement.len()
    }

    fn clear_cached_statements(&mut self) -> BoxFuture<'_, Result<(), Error>> {
        Box::pin(async move {
            while let Some((statement_id, _)) = self.inner.cache_statement.remove_lru() {
                self.inner
                    .stream
                    .send_packet(StmtClose {
                        statement: statement_id,
                    })
                    .await?;
            }

            Ok(())
        })
    }

    #[doc(hidden)]
    fn should_flush(&self) -> bool {
        !self.inner.stream.write_buffer().is_empty()
    }

    fn begin(&mut self) -> BoxFuture<'_, Result<Transaction<'_, Self::Database>, Error>>
    where
        Self: Sized,
    {
        Transaction::begin(self, None)
    }

    fn begin_with(
        &mut self,
        statement: impl Into<Cow<'static, str>>,
    ) -> BoxFuture<'_, Result<Transaction<'_, Self::Database>, Error>>
    where
        Self: Sized,
    {
        Transaction::begin(self, Some(statement.into()))
    }

    fn shrink_buffers(&mut self) {
        self.inner.stream.shrink_buffers();
    }
}
