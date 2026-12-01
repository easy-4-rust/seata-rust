"""A Docker observation failure must never establish empty ownership scope."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from tcc_load_matrix import cleanup_probe

OWNER='20261201_064017_46f0c224'


class CleanupProbeTests(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory(prefix='tcc-load-cleanup-probe-',dir='D:/codex-builds');self.addCleanup(self.directory.cleanup);self.path=Path(self.directory.name)

    def test_timeout_then_authoritative_empty_result(self):
        empty=subprocess.CompletedProcess([],0,b'',b'')
        with patch('tcc_load_matrix.subprocess.run',side_effect=[subprocess.TimeoutExpired('docker',30),empty]) as run,patch('tcc_load_matrix.time.sleep'):
            result=cleanup_probe(OWNER,self.path)
        self.assertEqual(result,dict(owner=OWNER,remaining=[],observation_attempts=2));self.assertEqual(run.call_count,2)
        self.assertIn('label=seata.tcc.load.owner='+OWNER,run.call_args.args[0])

    def test_repeated_timeout_never_means_no_containers(self):
        with patch('tcc_load_matrix.subprocess.run',side_effect=subprocess.TimeoutExpired('docker',30)) as run,patch('tcc_load_matrix.time.sleep'):
            with self.assertRaisesRegex(ValueError,'absence not established'):cleanup_probe(OWNER,self.path)
        self.assertEqual(run.call_count,3)

    def test_live_or_stopped_owned_container_is_not_ignored(self):
        found=subprocess.CompletedProcess([],0,b'owned-container-id\n',b'')
        with patch('tcc_load_matrix.subprocess.run',return_value=found) as run:
            with self.assertRaisesRegex(ValueError,'containers remain'):cleanup_probe(OWNER,self.path)
        self.assertEqual(run.call_count,1)


if __name__=='__main__':unittest.main()
