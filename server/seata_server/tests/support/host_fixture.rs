#![allow(dead_code, clippy::unwrap_used)]
#[path = "../../../../crates/seata_transport/tests/support/tls_peer.rs"]
pub mod tls_peer;
use std::{
    path::PathBuf,
    sync::atomic::{AtomicU64, Ordering},
    time::{SystemTime, UNIX_EPOCH},
};
static NEXT_DIRECTORY: AtomicU64 = AtomicU64::new(0);
/// 仅写入显式挂载的独占测试目录；Windows 默认 D 盘，不写仓库或用户配置。
pub struct Fixture {
    root: PathBuf,
    pub directory: PathBuf,
    pub pki: tls_peer::Pki,
    pub value: serde_json::Value,
}
impl Fixture {
    /// 参数为独占数据库端口及监听地址；返回只写自有挂载目录的测试夹具。
    pub fn new(port: u16, address: std::net::SocketAddr) -> Self {
        Self::with_timestamp(
            port,
            address,
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos(),
        )
    }
    /// 参数为端口、监听地址及显式时间样本；返回独占夹具，用于检验相同时间下的目录隔离。
    pub fn with_timestamp(port: u16, address: std::net::SocketAddr, timestamp: u128) -> Self {
        let root = if let Some(root) = std::env::var_os("SEATA_TC_HOST_TEST_ROOT") {
            PathBuf::from(root)
        } else {
            #[cfg(windows)]
            {
                PathBuf::from("D:/Temp")
            }
            #[cfg(not(windows))]
            {
                panic!("explicit mounted SEATA_TC_HOST_TEST_ROOT required")
            }
        }
        .canonicalize()
        .unwrap();
        // 系统时钟可重复；进程内序号隔离并行夹具，已存在目录始终属于其他创建者。
        let directory = (0..128)
            .find_map(|_| {
                let sequence = NEXT_DIRECTORY.fetch_add(1, Ordering::Relaxed);
                let candidate = root.join(format!(
                    "seata-tc-host-{}-{timestamp}-{sequence}",
                    std::process::id()
                ));
                match std::fs::create_dir(&candidate) {
                    Ok(()) => Some(candidate),
                    Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => None,
                    Err(error) => panic!("cannot create owned fixture directory: {error}"),
                }
            })
            .unwrap();
        let pki = tls_peer::Pki::new();
        for (name, bytes) in [
            ("ca.der", &pki.root[..]),
            ("server.der", &pki.server_certificate[..]),
            ("server.key", &pki.server_key[..]),
            ("password", &b"tc-store-owned-fixture-only"[..]),
            ("tm.secret", &b"owned-tc-host-tm-secret"[..]),
            ("rm.secret", &b"owned-tc-host-rm-secret"[..]),
        ] {
            std::fs::write(directory.join(name), bytes).unwrap();
        }
        let value = serde_json::json!({"schema_version":1,"listen":address.to_string(),"mysql":{"host":"127.0.0.1","port":port,"database":"tc_store","user":"root","password_file":"password","allow_loopback_plaintext":true,"ca_pem_file":null},"tls":{"client_ca_der_files":["ca.der"],"certificate_der_files":["server.der"],"private_key_der_file":"server.key"},"credentials":[{"application_id":"host-tm","group":"host-group","client_id":"host-tm-instance","role":"tm","secret_file":"tm.secret","resources":[]},{"application_id":"host-rm","group":"host-group","client_id":"host-rm-instance","role":"rm","secret_file":"rm.secret","resources":[{"branch_type":"at","resource_id":"mysql://exact-resource"}]}],"budgets":{"maximum_connections":16,"maximum_requests":128,"maximum_pending":8,"maximum_frame_bytes":65536,"io_timeout_ms":2000,"shutdown_timeout_ms":3000,"database_connections":8},"retry":{"base_ms":20,"maximum_ms":1000,"maximum_attempts":20,"concurrent":2,"batch_size":8,"interval_ms":20}});
        Self {
            root,
            directory,
            pki,
            value,
        }
    }
    pub fn executable(&self) -> PathBuf {
        let source = std::env::var_os("SEATA_TC_HOST_EXECUTABLE")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(env!("CARGO_BIN_EXE_seata-server")));
        let owned = self.directory.join("seata-server-under-test.exe");
        std::fs::copy(source, &owned).unwrap();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&owned, std::fs::Permissions::from_mode(0o700)).unwrap();
        }
        owned
    }
    pub fn export_runtime(&self) {
        if let Some(directory) = std::env::var_os("SEATA_TC_HOST_RUNTIME_EXPORT") {
            let directory = PathBuf::from(directory);
            assert!(directory.is_absolute());
            assert!(directory.is_dir());
            for name in [
                "ca.der",
                "server.der",
                "server.key",
                "password",
                "tm.secret",
                "rm.secret",
            ] {
                std::fs::copy(self.directory.join(name), directory.join(name)).unwrap();
            }
            let mut value = self.value.clone();
            value["listen"] = serde_json::json!("127.0.0.1:8091");
            value["mysql"]["port"] = serde_json::json!(3306);
            std::fs::write(
                directory.join("config.json"),
                serde_json::to_vec(&value).unwrap(),
            )
            .unwrap();
        }
    }
    pub fn config(&self) -> PathBuf {
        let path = self.directory.join("config.json");
        std::fs::write(&path, serde_json::to_vec(&self.value).unwrap()).unwrap();
        path
    }
}
impl Drop for Fixture {
    fn drop(&mut self) {
        if let Ok(path) = self.directory.canonicalize() {
            if path.parent() == Some(self.root.as_path())
                && path
                    .file_name()
                    .unwrap()
                    .to_string_lossy()
                    .starts_with("seata-tc-host-")
            {
                let _ = std::fs::remove_dir_all(path);
            }
        }
    }
}
