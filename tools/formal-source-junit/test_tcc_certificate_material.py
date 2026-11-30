"""Keep a renewed database server trust root separate from original/refusal material."""
from pathlib import Path
import unittest
from linux_tcc_security import LinuxTccSecurity
from linux_tcc_certificates import jdbc_url


class CertificateMaterial(unittest.TestCase):
    def setUp(self):
        self.security=LinuxTccSecurity.__new__(LinuxTccSecurity)
        self.security.client_material=Path('D:/codex-builds/client-a')
        self.security.renewed_client_material=Path('D:/codex-builds/client-b')
        self.security.refusal_material=Path('D:/codex-builds/refusal-only')

    def test_renewed_trust_mount_is_client_only_and_readonly(self):
        options=self.security.client_options(renewed=True)
        self.assertEqual(options,['--mount','type=bind,source=D:\\codex-builds\\client-b,target=/seata-tls,readonly','-e','SEATA_JAVA_MYSQL_TLS=/seata-tls'])

    def test_original_trust_remains_default(self):
        self.assertIn('source=D:\\codex-builds\\client-a,',self.security.client_options()[1])

    def test_renewal_cannot_mount_refusal_credentials(self):
        with self.assertRaises(ValueError):self.security.client_options(refusal=True,renewed=True)


    def test_multiline_jdbc_preserves_exact_overlap_and_old_urls(self):
        url='jdbc:mysql://127.0.0.1:3306/admission?sslMode=VERIFY_IDENTITY&trustCertificateKeyStoreUrl=file:/runtime/mysql-tls/trust.p12'
        document='store:\n  db:\n      url: '+url+'\n      user: tcc_tc\n'
        self.assertEqual(jdbc_url(document,'overlap'),url)
        self.assertEqual(jdbc_url(document,'old'),url.replace('/trust.p12','/trust-old.p12'))

    def test_ambiguous_multiline_jdbc_is_rejected(self):
        line='url: jdbc:mysql://127.0.0.1/admission?sslMode=VERIFY_IDENTITY&trust=/trust.p12\n'
        with self.assertRaises(ValueError):jdbc_url(line+line,'overlap')

    def test_unknown_jdbc_trust_is_rejected(self):
        with self.assertRaises(ValueError):jdbc_url('url: jdbc:mysql://127.0.0.1/admission','unsafe')


if __name__=='__main__':unittest.main()
