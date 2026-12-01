"""Exercise lossless delta replay and the Windows reader/rename boundary."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from tcc_load_controls import delta


class DeltaTests(unittest.TestCase):
    def test_byte_deltas_reconstruct_exact_payloads(self):
        for before,after in [(b'',b''),(b'a',b''),(b'',b'new'),(b'prefix',b'prefix-more'),(b'prefix-tail',b'prefix-different-tail'),('中文旧值'.encode(),'中文新值'.encode()),(bytes(range(256)),bytes(reversed(range(256)))),(b'p'*2097152+b'old'+b's'*2097152,b'p'*2097152+b'new'+b's'*2097152)]:
            with self.subTest(before=before,after=after):
                patch=delta(before,after);at=patch['offset'];length=patch['remove_bytes']
                self.assertEqual(before[:at]+bytes.fromhex(patch['insert_hex'])+before[at+length:],after)
                self.assertEqual(patch['original_sha256'],hashlib.sha256(before).hexdigest())
                self.assertEqual(patch['modified_sha256'],hashlib.sha256(after).hexdigest())

    @unittest.skipUnless(os.name=='nt','requires the actual Windows file sharing implementation')
    def test_unique_immutable_publish_survives_open_previous_snapshot(self):
        with tempfile.TemporaryDirectory(prefix='tcc-load-handoff-',dir='D:/codex-builds') as directory:
            root=Path(directory);old=root/'round-0.json';pending=root/'round-1.tmp';published=root/'round-1.json'
            old.write_bytes(b'old-complete-snapshot');pending.write_bytes(b'new-complete-snapshot')
            with old.open('rb') as reader:
                with self.assertRaises(PermissionError):os.replace(pending,old)
                os.replace(pending,published)
                self.assertEqual(reader.read(),b'old-complete-snapshot')
                self.assertEqual(published.read_bytes(),b'new-complete-snapshot')


if __name__=='__main__':unittest.main()
