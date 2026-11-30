"""Keep retired and rotated TCC credentials out of public evidence."""
import unittest
from linux_tcc_security import LinuxTccSecurity


class CredentialRedaction(unittest.TestCase):
    def setUp(self):
        self.security = LinuxTccSecurity.__new__(LinuxTccSecurity)
        self.security.passwords = dict(tcc_rm_one='a'*48, tcc_rm_two='b'*48)
        self.security.rotated_secrets = {}

    def test_both_generations_are_redacted_after_restoration(self):
        for letter in ['c', 'd']:
            self.security.remember_rotated_password('tcc_rm_two', letter*48)
        value=' '.join(letter*48 for letter in ['a','b','c','d'])
        expected='[tcc_rm_one-password] [tcc_rm_two-password] [tcc_rm_two-rotated-password] [tcc_rm_two-rotated-password]'
        self.assertEqual(self.security.redact(value),expected)
        self.assertEqual(self.security.redact_bytes(value.encode()),expected.encode())

    def test_invalid_or_shared_rotated_password_is_rejected(self):
        for user,password in [('tcc_tc','c'*48),('tcc_rm_one','a'*48),('tcc_rm_one','c'*47),('tcc_rm_one',"'"*48)]:
            with self.assertRaises(ValueError):self.security.remember_rotated_password(user,password)

    def test_separate_roles_cannot_share_new_secret(self):
        self.security.remember_rotated_password('tcc_rm_one','c'*48)
        with self.assertRaises(ValueError):self.security.remember_rotated_password('tcc_rm_two','c'*48)


if __name__=='__main__':unittest.main()
