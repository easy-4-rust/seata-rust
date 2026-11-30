"""Regression for a real empty/partial ready.json visibility race."""
import json
from pathlib import Path
import shutil
import tempfile
import threading
import time
import unittest
from linux_tcc_tc_mtls import ready_json


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.folder=Path(tempfile.mkdtemp(prefix='tcc-tls-ready-',dir='D:/Temp')).resolve()
        self.assertTrue(self.folder.is_relative_to(Path('D:/Temp').resolve()))
        self.file=self.folder/'ready.json';self.file.write_bytes(b'')
    def tearDown(self):
        self.assertTrue(self.folder.resolve().is_relative_to(Path('D:/Temp').resolve()))
        shutil.rmtree(self.folder)
    def test_waits_for_empty_and_partially_written_document(self):
        def writer():
            time.sleep(.06)
            with self.file.open('wb') as stream:
                stream.write(b'{"ready":');stream.flush();time.sleep(.06);stream.write(b'true}');stream.flush()
        thread=threading.Thread(target=writer);thread.start()
        try:self.assertEqual(ready_json(self.file,lambda:True,1),dict(ready=True))
        finally:thread.join(timeout=2)
        self.assertFalse(thread.is_alive())
    def test_stopped_owner_does_not_hide_incomplete_document(self):
        with self.assertRaisesRegex(RuntimeError,'readiness document incomplete'):ready_json(self.file,lambda:False,1)
    def test_incomplete_document_has_bounded_deadline(self):
        with self.assertRaisesRegex(RuntimeError,'readiness document incomplete'):ready_json(self.file,lambda:True,0)


if __name__=='__main__':unittest.main()
