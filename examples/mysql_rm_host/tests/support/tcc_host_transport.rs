//! TCC 原 TC 联试的显式传输选择，不改变默认明文夹具。
use seata_transport::TlsClientConfig;
use std::path::PathBuf;

/// 对应 Java: NettyClientBootstrap；测试生产者的显式 mTLS 配置桥接。
pub(super) struct TccHostTransport;
impl TccHostTransport {
    fn settings() -> Option<TlsClientConfig> {
        let folder = PathBuf::from(std::env::var_os("SEATA_TCC_TC_TLS_MATERIAL")?);
        assert!(folder.is_absolute());
        let read = |name| std::fs::read(folder.join(name)).unwrap();
        Some(
            TlsClientConfig::new(
                "seata.example.test".into(),
                vec![read("root.der")],
                vec![read("client.der")],
                read("client.key.der"),
            )
            .unwrap(),
        )
    }
    /// 参数为原 RM 构造器；返回仅在显式材料存在时启用 TLS 的同一构造器。
    pub(super) fn rm(
        builder: seata_rm::ResourceManagerBuilder,
    ) -> seata_rm::ResourceManagerBuilder {
        match Self::settings() {
            Some(tls) => builder.transport_tls(tls),
            None => builder,
        }
    }
    /// 参数为原 TM 构造器；返回保留原超时/身份且显式选择 TLS 的同一构造器。
    pub(super) fn tm(
        builder: seata_tm::TransactionManagerBuilder,
    ) -> seata_tm::TransactionManagerBuilder {
        match Self::settings() {
            Some(tls) => builder.transport_tls(tls),
            None => builder,
        }
    }
}
