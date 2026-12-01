"""A mounted marker can exist before its JSON writer finishes."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from tc250_gnu_at_observer import wait_json


class LiveProcess:
    def poll(self):return None


class JsonHandoff(unittest.TestCase):
    def test_incomplete_existing_file_waits_for_complete_payload(self):
        with tempfile.TemporaryDirectory(prefix='tc250-json-wait-',dir='D:/Temp') as folder:
            root=Path(folder).resolve();self.assertTrue(root.is_relative_to(Path('D:/Temp').resolve()));path=root/'held.json';path.write_bytes(b'{"id":')
            def finish():
                time.sleep(.04);path.write_text(json.dumps({'id':7,'original':True}),encoding='utf-8')
            writer=threading.Thread(target=finish);writer.start()
            try:self.assertEqual(wait_json(path,LiveProcess(),1),{'id':7,'original':True})
            finally:writer.join()

    def test_persistently_invalid_marker_is_not_promoted_to_success(self):
        with tempfile.TemporaryDirectory(prefix='tc250-json-wait-',dir='D:/Temp') as folder:
            root=Path(folder).resolve();self.assertTrue(root.is_relative_to(Path('D:/Temp').resolve()));path=root/'held.json';path.write_bytes(b'{')
            with self.assertRaises(TimeoutError):wait_json(path,LiveProcess(),.04)


if __name__=='__main__':unittest.main()
