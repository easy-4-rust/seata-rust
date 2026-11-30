#![allow(clippy::unwrap_used)]
use rcgen::{
    BasicConstraints, CertificateParams, DnType, ExtendedKeyUsagePurpose, IsCa, Issuer, KeyPair,
    KeyUsagePurpose,
};
use std::path::Path;

/// 同一根/SAN 下两套不同客户端密钥的续期夹具，仅导出至运行器指定的 D/E 盘目录。
pub struct RenewalPki;
impl RenewalPki {
    pub fn export(folder: &Path) {
        assert!(
            folder.is_absolute()
                && (folder.starts_with("D:/codex-builds") || folder.starts_with("E:/codex-builds"))
        );
        std::fs::create_dir_all(folder).unwrap();
        let mut params = CertificateParams::default();
        params
            .distinguished_name
            .push(DnType::CommonName, "Seata renewal fixture root");
        params.is_ca = IsCa::Ca(BasicConstraints::Unconstrained);
        params.key_usages.push(KeyUsagePurpose::KeyCertSign);
        let key = KeyPair::generate().unwrap();
        let root = params.self_signed(&key).unwrap().der().to_vec();
        let issuer = Issuer::new(params, key);
        let issue = |name: &str, usage| {
            let key = KeyPair::generate().unwrap();
            let mut params = CertificateParams::new(vec![name.into()]).unwrap();
            params.distinguished_name.push(DnType::CommonName, name);
            params.extended_key_usages.push(usage);
            (
                params.signed_by(&key, &issuer).unwrap().der().to_vec(),
                key.serialize_der(),
            )
        };
        let (server, server_key) = issue("seata.example.test", ExtendedKeyUsagePurpose::ServerAuth);
        let (client, client_key) = issue(
            "seata-client.example.test",
            ExtendedKeyUsagePurpose::ClientAuth,
        );
        let (renewed, renewed_key) = issue(
            "seata-client.example.test",
            ExtendedKeyUsagePurpose::ClientAuth,
        );
        let (unapproved, unapproved_key) = issue(
            "seata-client.example.test",
            ExtendedKeyUsagePurpose::ClientAuth,
        );
        let first = seata_transport::TlsClientConfig::new(
            "seata.example.test".into(),
            vec![root.clone()],
            vec![client.clone()],
            client_key.clone(),
        )
        .unwrap();
        let second = seata_transport::TlsClientConfig::new(
            "seata.example.test".into(),
            vec![root.clone()],
            vec![renewed.clone()],
            renewed_key.clone(),
        )
        .unwrap();
        assert_eq!(first.peer_trust_binding(), second.peer_trust_binding());
        assert_ne!(client, renewed);
        assert_ne!(client_key, renewed_key);
        for (name, bytes) in [
            ("root.der", root),
            ("server.der", server),
            ("server.key.der", server_key),
            ("client.der", client),
            ("client.key.der", client_key),
            ("renewed-client.der", renewed),
            ("renewed-client.key.der", renewed_key),
            ("unapproved-client.der", unapproved),
            ("unapproved-client.key.der", unapproved_key),
        ] {
            std::fs::write(folder.join(name), bytes).unwrap();
        }
        std::fs::write(
            folder.join("peer-trust-binding.bin"),
            first.peer_trust_binding(),
        )
        .unwrap();
    }
}
