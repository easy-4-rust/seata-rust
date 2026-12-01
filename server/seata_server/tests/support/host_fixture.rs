#![allow(dead_code, clippy::unwrap_used)]
#[path = "../../../../crates/seata_transport/tests/support/tls_peer.rs"]
pub mod tls_peer;
use std::{
    path::PathBuf,
    time::{SystemTime, UNIX_EPOCH},
};
/// 仅写入独占 D 盘临时目录的测试材料，不写仓库或用户配置。
pub struct Fixture {
    pub directory: PathBuf,
    pub pki: tls_peer::Pki,
    pub value: serde_json::Value,
}
impl Fixture {
    pub fn new(port: u16, address: std::net::SocketAddr) -> Self {
        let directory = PathBuf::from(format!(
            "D:/Temp/seata-tc-host-{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir(&directory).unwrap();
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
            directory,
            pki,
            value,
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
            let parent = PathBuf::from("D:/Temp").canonicalize().unwrap();
            if path.parent() == Some(parent.as_path())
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
