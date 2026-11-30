use crate::{
    host_database_tls_settings::HostDatabaseTlsSettings, host_settings::HostSettings,
    HostArguments, HostError,
};
use seata_at::MySqlJdbcProfile;
use seata_client::ClientConfig;
use seata_db_mysql::MySqlOptions;
use seata_observability::MetricsServerConfig;
use seata_rm::JournalOptions;
use seata_transport::TlsClientConfig;
use std::{
    fs::File,
    io::Read,
    path::{Path, PathBuf},
    time::Duration,
};

/// 所有静态配置与受限材料均已校验的宿主资产，不建立数据库或登记连接。
/// 对应 Java: 客户端及数据源初始化配置职责；Rust 显式运行资产扩展。
pub struct HostConfig {
    structured_logs: Option<crate::host_logging_settings::HostLoggingSettings>,
    pub(crate) log_sampler: Option<seata_observability::StructuredLogSampler>,
    pub(crate) client: ClientConfig,
    pub(crate) database: MySqlOptions,
    pub(crate) profile: Option<MySqlJdbcProfile>,
    pub(crate) transaction_mode: crate::HostTransactionMode,
    pub(crate) journal_path: PathBuf,
    pub(crate) journal_options: JournalOptions,
    pub(crate) metrics: MetricsServerConfig,
    pub(crate) tls: Option<TlsClientConfig>,
    pub(crate) extra_data: Option<String>,
    pub(crate) owner_stop_scope: Option<[u8; 32]>,
    pub(crate) xa_permissions: Option<Duration>,
    pub(crate) at_permissions: Option<(seata_db_mysql::MySqlAtAccessPlan, Duration)>,
}
impl HostConfig {
    /// 参数为已解析绝对文档路径；返回完全静态校验资产，错误仅带固定阶段。
    pub fn load(args: &HostArguments) -> Result<Self, HostError> {
        Self::load_inner(args, false)
    }
    /// 参数为部署文档路径；返回仅允许程序化 TCC 绑定的静态配置，不访问数据库/TC 或日志。
    /// 不证明业务对象已经安装；必须交给 start_tcc 或 start_tcc_controlled。
    #[cfg(feature = "tcc")]
    pub fn load_tcc(args: &HostArguments) -> Result<Self, HostError> {
        Self::load_inner(args, true)
    }
    fn load_inner(args: &HostArguments, allow_tcc: bool) -> Result<Self, HostError> {
        let client = ClientConfig::from_json(&read_bounded(&args.client_config)?)
            .map_err(|_| HostError::config("client_document"))?;
        if !client.rm_enabled() {
            return Err(HostError::config("rm_role_required"));
        }
        let settings: HostSettings = serde_json::from_slice(&read_bounded(&args.host_config)?)
            .map_err(|_| HostError::config("host_document"))?;
        if settings.schema_version != 1 {
            return Err(HostError::config("host_schema"));
        }
        if settings.transaction_mode == crate::HostTransactionMode::Tcc {
            if !cfg!(feature = "tcc") {
                return Err(HostError::config("transaction_mode"));
            }
            if !allow_tcc {
                return Err(HostError::config("tcc_embedding_required"));
            }
            if settings.database.maximum_connections < 2 {
                return Err(HostError::config("database_configuration"));
            }
            if settings.database.jdbc_profile.is_some()
                || settings.at_permissions.is_some()
                || settings.xa_permissions.is_some()
            {
                return Err(HostError::config("tcc_cross_mode_configuration"));
            }
        } else if allow_tcc {
            return Err(HostError::config("transaction_mode"));
        }
        if settings.transaction_mode == crate::HostTransactionMode::Xa && !cfg!(feature = "xa") {
            return Err(HostError::config("transaction_mode"));
        }
        if settings.transaction_mode == crate::HostTransactionMode::Xa
            && settings.database.maximum_connections < 2
        {
            return Err(HostError::config("database_configuration"));
        }
        if settings.transaction_mode == crate::HostTransactionMode::Xa
            && (settings.database.jdbc_profile.is_some() || settings.at_permissions.is_some())
        {
            return Err(HostError::config("xa_at_configuration"));
        }
        let xa_permissions = settings
            .xa_permissions
            .map(|access| {
                if settings.transaction_mode != crate::HostTransactionMode::Xa
                    || !(100..=30_000).contains(&access.check_timeout_ms)
                {
                    return Err(HostError::config("xa_permissions"));
                }
                Ok(Duration::from_millis(access.check_timeout_ms))
            })
            .transpose()?;
        if let Some(logging) = &settings.structured_logs {
            logging.validate()?;
        }
        let at_permissions = settings
            .at_permissions
            .map(|settings| {
                if !(100..=30_000).contains(&settings.check_timeout_ms) {
                    return Err(HostError::config("at_permissions"));
                }
                let plan = seata_db_mysql::MySqlAtAccessPlan::new(settings.business_tables)
                    .map_err(|_| HostError::config("at_permissions"))?;
                Ok((plan, Duration::from_millis(settings.check_timeout_ms)))
            })
            .transpose()?;
        if client.requires_tls() != settings.tc_tls.is_some() {
            return Err(HostError::config("tc_tls_policy"));
        }
        if !client.tm_enabled() && settings.owner_stop_scope_env.is_some() {
            return Err(HostError::config("tm_stop_scope"));
        }
        let profile = match settings.transaction_mode {
            crate::HostTransactionMode::At => Some(
                MySqlJdbcProfile::from_storage_code(
                    settings
                        .database
                        .jdbc_profile
                        .ok_or_else(|| HostError::config("host_document"))?,
                )
                .ok_or_else(|| HostError::config("jdbc_profile"))?,
            ),
            crate::HostTransactionMode::Xa | crate::HostTransactionMode::Tcc => None,
        };
        let journal_path = settings.journal.path;
        if !journal_path.is_absolute() || !journal_path.parent().is_some_and(Path::is_dir) {
            return Err(HostError::config("journal_path"));
        }
        let journal_options = JournalOptions::new(
            settings.journal.max_branches,
            settings.journal.max_file_bytes,
            settings.journal.max_record_bytes,
            settings.journal.max_leases,
        )
        .map_err(|_| HostError::config("journal_budget"))?;
        let password = secret(&settings.database.password_env, 65536)?;
        let metrics = MetricsServerConfig::new(
            settings.metrics.address,
            secret(&settings.metrics.token_env, 128)?,
        )
        .map_err(|_| HostError::config("metrics_configuration"))?;
        let extra_data = settings
            .registration_extra_data_env
            .as_deref()
            .map(|name| secret(name, 32767))
            .transpose()?;
        let owner_stop_scope = settings
            .owner_stop_scope_env
            .as_deref()
            .map(|name| {
                let value = secret(name, 64)?;
                if value.len() != 64 || !value.bytes().all(|b| b.is_ascii_hexdigit()) {
                    return Err(HostError::config("stop_scope"));
                }
                let mut bytes = [0; 32];
                for (index, slot) in bytes.iter_mut().enumerate() {
                    *slot = u8::from_str_radix(&value[index * 2..index * 2 + 2], 16)
                        .map_err(|_| HostError::config("stop_scope"))?;
                }
                Ok(bytes)
            })
            .transpose()?;
        let db = settings.database;
        let mut database = MySqlOptions::new(db.host, db.port, db.user, password, db.database)
            .and_then(|o| {
                o.pool_limits(
                    db.maximum_connections,
                    Duration::from_millis(db.acquire_timeout_ms),
                )
            })
            .and_then(|o| o.operation_timeout(Duration::from_millis(db.operation_timeout_ms)))
            .map_err(|_| HostError::config("database_configuration"))?;
        if settings.transaction_mode == crate::HostTransactionMode::At {
            database = database
                .with_java_tc_mysql_db_lock_profile()
                .require_at_jdbc_profile_binding();
        }
        if db.no_auto_value_on_zero {
            database = database.with_no_auto_value_on_zero();
        }
        database = match db.tls {
            HostDatabaseTlsSettings::InsecureLoopback => database
                .with_insecure_loopback_tls()
                .map_err(|_| HostError::config("database_tls"))?,
            HostDatabaseTlsSettings::VerifyIdentity {
                ca_pem,
                client_certificate_pem,
                client_private_key_pem,
            } => {
                if client_certificate_pem.is_some() != client_private_key_pem.is_some() {
                    return Err(HostError::config("database_tls_identity"));
                }
                if let Some(path) = ca_pem {
                    database = database
                        .with_tls_ca_pem(read_bounded(&path)?)
                        .map_err(|_| HostError::config("database_tls_ca"))?;
                }
                if let (Some(cert), Some(key)) = (client_certificate_pem, client_private_key_pem) {
                    database = database
                        .with_tls_client_identity_pem(read_bounded(&cert)?, read_bounded(&key)?)
                        .map_err(|_| HostError::config("database_tls_identity"))?;
                }
                database
            }
        };
        let tls = settings
            .tc_tls
            .map(|tls| {
                if tls.roots_der.is_empty()
                    || tls.roots_der.len() > 32
                    || tls.certificate_chain_der.is_empty()
                    || tls.certificate_chain_der.len() > 32
                {
                    return Err(HostError::config("tc_tls_budget"));
                }
                // 先逐项施加文件预算；最终总量及证书语法由正式 TLS 构造器再次核验。
                let mut total = 0;
                let mut material = |path: &Path| {
                    let bytes = read_bounded(path)?;
                    total += bytes.len();
                    if total > 1_048_576 {
                        return Err(HostError::config("tc_tls_budget"));
                    }
                    Ok(bytes)
                };
                let roots = tls
                    .roots_der
                    .iter()
                    .map(|p| material(p))
                    .collect::<Result<Vec<_>, _>>()?;
                let chain = tls
                    .certificate_chain_der
                    .iter()
                    .map(|p| material(p))
                    .collect::<Result<Vec<_>, _>>()?;
                TlsClientConfig::new(
                    tls.server_name,
                    roots,
                    chain,
                    material(&tls.private_key_der)?,
                )
                .map_err(|_| HostError::config("tc_tls_material"))
            })
            .transpose()?;
        Ok(Self {
            structured_logs: settings.structured_logs,
            log_sampler: None,
            client,
            database,
            profile,
            transaction_mode: settings.transaction_mode,
            journal_path,
            journal_options,
            metrics,
            tls,
            extra_data,
            owner_stop_scope,
            at_permissions,
            xa_permissions,
        })
    }
    /// 无参数；显式创建新日志文件并安装本进程订阅器，返回必须在业务关闭后 finish 的控制器。
    /// 缺省配置返回 None，不创建文件或安装全局值；MySqlRmHost::start 不隐式调用本方法。
    pub async fn start_process_logging(&mut self) -> Result<Option<crate::HostLog>, HostError> {
        if let Some(settings) = self.structured_logs.take() {
            let (logs, sampler) = crate::HostLog::start(settings).await?;
            self.log_sampler = Some(sampler);
            Ok(Some(logs))
        } else {
            Ok(None)
        }
    }
}

fn secret(name: &str, maximum: usize) -> Result<String, HostError> {
    let mut bytes = name.bytes();
    if name.len() > 128
        || !bytes
            .next()
            .is_some_and(|b| b.is_ascii_alphabetic() || b == b'_')
        || !bytes.all(|b| b.is_ascii_alphanumeric() || b == b'_')
    {
        return Err(HostError::config("environment_reference"));
    }
    let value = std::env::var(name).map_err(|_| HostError::config("environment"))?;
    if value.len() > maximum {
        return Err(HostError::config("environment_budget"));
    }
    Ok(value)
}
fn read_bounded(path: &Path) -> Result<Vec<u8>, HostError> {
    let invalid = || HostError::config("configuration_file");
    if !path.is_absolute() {
        return Err(invalid());
    }
    if !std::fs::metadata(path).map_err(|_| invalid())?.is_file() {
        return Err(invalid());
    }
    let file = File::open(path).map_err(|_| invalid())?;
    let metadata = file.metadata().map_err(|_| invalid())?;
    if !metadata.is_file() || metadata.len() == 0 || metadata.len() > 65536 {
        return Err(invalid());
    }
    let mut bytes = Vec::new();
    file.take(65537)
        .read_to_end(&mut bytes)
        .map_err(|_| invalid())?;
    if bytes.is_empty() || bytes.len() > 65536 {
        return Err(invalid());
    }
    Ok(bytes)
}
