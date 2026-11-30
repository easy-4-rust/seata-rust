#![allow(clippy::unwrap_used)]
use rcgen::{
    BasicConstraints, CertificateParams, DnType, ExtendedKeyUsagePurpose, IsCa, Issuer, KeyPair,
    KeyUsagePurpose,
};
use std::path::Path;

/// 自有 MySQL 宿主联试证书；私钥只导出到明确的 D/E 盘运行目录。
pub struct MySqlHostPki;
impl MySqlHostPki {
    /// 参数为自有运行目录；返回真实 IP 身份、错误 SAN 及无关根的客户端材料。
    pub fn export(folder: &Path) {
        assert!(
            folder.is_absolute()
                && (folder.starts_with("D:/codex-builds") || folder.starts_with("E:/codex-builds"))
        );
        std::fs::create_dir_all(folder).unwrap();
        for prefix in ["", "other-"] {
            let mut params = CertificateParams::default();
            params.distinguished_name.push(
                DnType::CommonName,
                format!("{prefix}MySQL host fixture root"),
            );
            params.is_ca = IsCa::Ca(BasicConstraints::Unconstrained);
            params.key_usages.push(KeyUsagePurpose::KeyCertSign);
            let key = KeyPair::generate().unwrap();
            std::fs::write(
                folder.join(format!("{prefix}ca.der")),
                params.self_signed(&key).unwrap().der(),
            )
            .unwrap();
            let issuer = Issuer::new(params, key);
            for (label, name, usage) in [
                ("server", "127.0.0.1", ExtendedKeyUsagePurpose::ServerAuth),
                (
                    "wrong-san",
                    "other.mysql.example.test",
                    ExtendedKeyUsagePurpose::ServerAuth,
                ),
                (
                    "client",
                    "mysql-client.example.test",
                    ExtendedKeyUsagePurpose::ClientAuth,
                ),
            ] {
                let key = KeyPair::generate().unwrap();
                let mut params = CertificateParams::new(vec![name.into()]).unwrap();
                params.distinguished_name.push(DnType::CommonName, name);
                params.extended_key_usages.push(usage);
                let certificate = params.signed_by(&key, &issuer).unwrap();
                std::fs::write(
                    folder.join(format!("{prefix}{label}.der")),
                    certificate.der(),
                )
                .unwrap();
                std::fs::write(
                    folder.join(format!("{prefix}{label}.key.der")),
                    key.serialize_der(),
                )
                .unwrap();
            }
        }
    }
}
