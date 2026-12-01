use super::{
    tc_coordinator::TcCoordinator, tc_listener_security::TcListenerSecurity, tc_session::TcSession,
};
use crate::{
    MySqlTransactionStore, RmChannelKey, RmChannelRegistry, StoreError, TcAccessPolicy,
    TcIdGenerator, TcRole, TcServerConfig, TcServiceError,
};
use seata_protocol::protocol::{RegisterRMResponse, RegisterTMResponse};
use seata_protocol::v1::ProtocolEncoderV1;
use seata_protocol::{Message, RequestType};
use seata_transport::{ConnectionHandle, TcpConnection};
use sha2::{Digest, Sha256};
use std::{collections::HashSet, sync::Arc};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::watch,
    task::JoinSet,
};

/// 有界原生 TC 请求服务，注册身份不可由事务帧改写；明文仅回环，远程须显式 mTLS。
/// 对应 Java: org.apache.seata.core.rpc.netty.NettyRemotingServer 与 DefaultCoordinator 的请求接入职责。
pub struct TcServer {
    store: MySqlTransactionStore,
    config: TcServerConfig,
    policy: TcAccessPolicy,
    channels: RmChannelRegistry,
    ids: TcIdGenerator,
    coordinator: TcCoordinator,
}
impl TcServer {
    /// 参数为显式配置、已安装迁移的原存储及授权表；返回未监听、未自动启动调度器的服务。
    pub fn new(
        config: TcServerConfig,
        store: MySqlTransactionStore,
        policy: TcAccessPolicy,
    ) -> Result<Self, TcServiceError> {
        let channels =
            RmChannelRegistry::new(4096, config.io_timeout).map_err(|_| TcServiceError::Invalid)?;
        Ok(Self {
            store: store.clone(),
            ids: TcIdGenerator::new(store.pool().clone()),
            coordinator: TcCoordinator::new(
                store,
                config.advertised,
                channels.clone(),
                config.io_timeout,
            )?,
            config,
            policy,
            channels,
        })
    }
    /// 无参数；返回当前登记资源路由数，不授予修改目录权限。
    pub fn registered_channels(&self) -> Result<usize, TcServiceError> {
        self.channels
            .registered_channels()
            .map_err(|_| TcServiceError::Unknown)
    }
    /// 参数为显式退避/并发预算；返回复用本服务已认证目录的调度器，启动/停止由宿主监督。
    pub fn retry_scheduler(
        &self,
        policy: crate::RetryPolicy,
    ) -> Result<crate::RetryScheduler<RmChannelRegistry>, TcServiceError> {
        Ok(crate::RetryScheduler::new(
            self.store.clone(),
            self.channels.clone(),
            policy,
            self.config.io_timeout,
        )?)
    }
    /// 参数为已绑定的同一回环监听器及停止信号；监督有界会话，停止取消会话并回收自己的路由。
    /// 取消中的请求可能已持久化，客户端必须沿用原事务核对，不能据断连推断失败。
    pub async fn serve(
        self: Arc<Self>,
        listener: TcpListener,
        shutdown: watch::Receiver<bool>,
    ) -> Result<(), TcServiceError> {
        self.serve_inner(listener, shutdown, TcListenerSecurity::Plain)
            .await
    }
    /// 参数为原监听器、强制双向认证 TLS 配置和停止信号；握手失败不降级且不发号。
    #[cfg(feature = "tls")]
    pub async fn serve_tls(
        self: Arc<Self>,
        listener: TcpListener,
        tls: crate::TcTlsConfig,
        shutdown: watch::Receiver<bool>,
    ) -> Result<(), TcServiceError> {
        self.serve_inner(listener, shutdown, TcListenerSecurity::Tls(tls))
            .await
    }
    async fn serve_inner(
        self: Arc<Self>,
        listener: TcpListener,
        mut shutdown: watch::Receiver<bool>,
        security: TcListenerSecurity,
    ) -> Result<(), TcServiceError> {
        if self.config.tls_required && matches!(security, TcListenerSecurity::Plain) {
            return Err(TcServiceError::Invalid);
        }
        if listener.local_addr().map_err(|_| TcServiceError::Invalid)? != self.config.advertised {
            return Err(TcServiceError::Invalid);
        }
        let mut sessions = JoinSet::new();
        let result = loop {
            if *shutdown.borrow() || shutdown.has_changed().is_err() {
                break Ok(());
            }
            tokio::select! {biased;
                changed=shutdown.changed()=>{if changed.is_err()||*shutdown.borrow() {break Ok(());}}
                finished=sessions.join_next(),if !sessions.is_empty()=>{
                    match finished {Some(Ok(Ok(())))=>{},Some(Ok(Err(error)))=>break Err(error),Some(Err(_))=>break Err(TcServiceError::Unknown),None=>{}}
                }
                accepted=listener.accept(),if sessions.len()<self.config.maximum_connections=>{
                    match accepted {
                        Ok((stream,_))=>{let server=self.clone();let stop=shutdown.clone();let security=security.clone();sessions.spawn(async move {server.session(stream,stop,security).await});}
                        Err(_)=>break Err(TcServiceError::Unknown),
                    }
                }
            }
        };
        sessions.abort_all();
        while sessions.join_next().await.is_some() {}
        result
    }
    async fn session(
        &self,
        stream: TcpStream,
        mut stop: watch::Receiver<bool>,
        security: TcListenerSecurity,
    ) -> Result<(), TcServiceError> {
        let deadline = tokio::time::Instant::now() + self.config.io_timeout;
        let (mut connection, peer_certificate_sha256) = match security {
            TcListenerSecurity::Plain => (
                TcpConnection::accept(stream, self.config.connection)
                    .map_err(|_| TcServiceError::Invalid)?,
                None,
            ),
            #[cfg(feature = "tls")]
            TcListenerSecurity::Tls(tls) => {
                // 不可信客户端不得触发持久序列或注册处理；停止取消整个握手。
                let stream = tokio::select! {biased;_=stop.changed()=>return Ok(()), result=tls.accept(stream,deadline)=>match result {Ok(stream)=>stream,Err(_)=>return Ok(())}};
                // 指纹只取自同一已认证物理连接，不读取客户端声明或转发字段。
                let Some(certificate) = stream
                    .get_ref()
                    .1
                    .peer_certificates()
                    .and_then(|chain| chain.first())
                else {
                    return Ok(());
                };
                let fingerprint: [u8; 32] = Sha256::digest(certificate.as_ref()).into();
                (
                    TcpConnection::from_stream(stream, self.config.connection)
                        .map_err(|_| TcServiceError::Invalid)?,
                    Some(fingerprint),
                )
            }
        };
        let id = self.ids.next_id().await?;
        let mut session = TcSession {
            principal: None,
            peer_certificate_sha256,
            resources: HashSet::new(),
            requests: HashSet::new(),
            connection_id: id,
            generation: connection.handle().generation(),
            channels: self.channels.clone(),
        };
        loop {
            if *stop.borrow() || stop.has_changed().is_err() {
                break;
            }
            if session.principal.is_none() && tokio::time::Instant::now() >= deadline {
                break;
            }
            let inbound = async {
                if session.principal.is_none() {
                    tokio::time::timeout_at(deadline, connection.next_request())
                        .await
                        .ok()
                        .flatten()
                } else {
                    connection.next_request().await
                }
            };
            let event = tokio::select! {biased;_=stop.changed()=>None,event=inbound=>event};
            let Some(event) = event else {
                break;
            };
            let frame = event.message();
            if frame.message_type != RequestType::RequestSync
                || session.requests.len() >= self.config.maximum_requests
                || !session.requests.insert(frame.id)
            {
                break;
            }
            let Some(message) = frame.body.clone() else {
                break;
            };
            let registered = matches!(
                message,
                Message::RegisterTMRequest(_) | Message::RegisterRMRequest(_)
            );
            if registered {
                let (reply, accepted) = self.register(&mut session, message, event.connection());
                if event.respond(reply, self.config.io_timeout).await.is_err() || !accepted {
                    break;
                }
                continue;
            }
            let Some(principal) = session.principal.as_ref() else {
                break;
            };
            let digest: [u8; 32] = Sha256::digest(
                ProtocolEncoderV1::new(self.config.connection.frame_limits())
                    .encode(frame)
                    .map_err(|_| TcServiceError::Invalid)?,
            )
            .into();
            let operation = format!("wire:{}:{}", session.connection_id, frame.id);
            match self
                .coordinator
                .dispatch(principal, &session.resources, &operation, digest, message)
                .await
            {
                Ok(reply) => {
                    if event.respond(reply, self.config.io_timeout).await.is_err() {
                        break;
                    }
                }
                Err(TcServiceError::Store(
                    error @ (StoreError::Database | StoreError::Corrupt),
                )) => return Err(error.into()),
                Err(_) => break,
            }
        }
        drop(session);
        let _ = connection.shutdown().await;
        Ok(())
    }
    fn register(
        &self,
        session: &mut TcSession,
        message: Message,
        connection: &ConnectionHandle,
    ) -> (Message, bool) {
        let (role, version, application, group, secret, resource) = match &message {
            Message::RegisterTMRequest(request) => (
                TcRole::Tm,
                request.version.as_str(),
                request.application_id.as_str(),
                request.transaction_service_group.as_str(),
                request.extra_data.as_str(),
                None,
            ),
            Message::RegisterRMRequest(request) => (
                TcRole::Rm,
                request.version.as_str(),
                request.application_id.as_deref().unwrap_or(""),
                request.transaction_service_group.as_str(),
                request.extra_data.as_deref().unwrap_or(""),
                request.resource_ids.as_deref(),
            ),
            _ => unreachable!("registration family checked before dispatch"),
        };
        let authenticated = self.policy.authenticate(
            role,
            application,
            group,
            secret,
            session.peer_certificate_sha256.as_ref(),
        );
        let accepted = (|| {
            if version.trim().is_empty()
                || version.len() > 64
                || version.chars().any(char::is_control)
            {
                return false;
            }
            let Ok(principal) = authenticated else {
                return false;
            };
            if session
                .principal
                .as_ref()
                .is_some_and(|existing| existing != &principal)
            {
                return false;
            }
            let mut resources = Vec::new();
            if let Some(resource) = resource {
                resources = principal
                    .resources
                    .iter()
                    .filter(|key| key.resource_id() == resource)
                    .cloned()
                    .collect();
                if resources.is_empty() {
                    return false;
                }
            }
            let keys: Result<Vec<_>, _> = resources
                .iter()
                .map(|resource| {
                    RmChannelKey::new(
                        principal.client_id.clone(),
                        resource.resource_id().into(),
                        resource.branch_type(),
                    )
                })
                .collect();
            let Ok(keys) = keys else {
                return false;
            };
            if self
                .channels
                .bind_authenticated(&keys, connection.clone())
                .is_err()
            {
                return false;
            }
            session.resources.extend(resources);
            session.principal = Some(principal);
            true
        })();
        let version = Some(env!("CARGO_PKG_VERSION").to_owned());
        (
            if role == TcRole::Tm {
                Message::RegisterTMResponse(RegisterTMResponse {
                    identified: accepted,
                    wire_version: version,
                })
            } else {
                Message::RegisterRMResponse(RegisterRMResponse {
                    identified: accepted,
                    wire_version: version,
                })
            },
            accepted,
        )
    }
}
