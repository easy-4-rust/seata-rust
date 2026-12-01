"""Actual subprocess output/argv/failure must be redacted before evidence writes."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from linux_tcc_security import LinuxTccSecurity
from tc250_gnu_tcc_security_service import GnuTccSecurityService

SECRET='fixture-only-random-role-password-0123456789abcdef'


class SecurityRedaction(unittest.TestCase):
    def service(self,folder):
        value=object.__new__(GnuTccSecurityService);value.out=Path(folder);value.env=os.environ|dict(TEMP='D:/Temp',TMP='D:/Temp');value.commands=[];value.security=object.__new__(LinuxTccSecurity);value.security.passwords={'tcc_rm_one':SECRET};value.security.rotated_secrets={};return value

    def command(self,service,code=0):
        return service.command('secret-probe',[sys.executable,'-B','-c',f'import sys; print("{SECRET}"); print("{SECRET}",file=sys.stderr); sys.exit({code})'])

    def test_stdout_stderr_and_argv_are_redacted_before_write(self):
        with tempfile.TemporaryDirectory(prefix='tc250-tcc-redaction-',dir='D:/Temp') as folder:
            service=self.service(folder);result=self.command(service);self.assertIn(SECRET.encode(),result.stdout)
            for path in Path(folder).iterdir():self.assertNotIn(SECRET.encode(),path.read_bytes())
            self.assertIn('[tcc_rm_one-password]',json.dumps(service.commands))

    def test_failed_command_diagnostic_is_redacted(self):
        with tempfile.TemporaryDirectory(prefix='tc250-tcc-redaction-',dir='D:/Temp') as folder:
            with self.assertRaises(RuntimeError) as error:self.command(self.service(folder),7)
            self.assertNotIn(SECRET,str(error.exception));self.assertIn('[tcc_rm_one-password]',str(error.exception))

    def test_nested_process_environment_is_redacted(self):
        with tempfile.TemporaryDirectory(prefix='tc250-tcc-redaction-',dir='D:/Temp') as folder:
            service=self.service(folder);result=service.public(dict(Config=dict(Env=['SEATA_MYSQL_PASSWORD='+SECRET])))
            self.assertEqual(result,dict(Config=dict(Env=['SEATA_MYSQL_PASSWORD=[tcc_rm_one-password]'])))


if __name__=='__main__':unittest.main()
