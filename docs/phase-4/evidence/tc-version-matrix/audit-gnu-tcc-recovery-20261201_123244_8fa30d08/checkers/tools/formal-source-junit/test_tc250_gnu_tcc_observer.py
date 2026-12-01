"""Marker may complete during the slower real Docker exit-status observation."""
from pathlib import Path
import tempfile
import unittest
from tc250_gnu_tcc_observer import wait_json


class TerminalMarker(unittest.TestCase):
    def test_reloads_completed_marker_after_observing_exit(self):
        with tempfile.TemporaryDirectory(prefix='tc250-tcc-observer-',dir='D:/Temp') as folder:
            path=Path(folder)/'completed.json'
            class Process:
                def poll(self):path.write_bytes(b'{"completed":true}');return 0
            self.assertEqual(wait_json(path,Process(),1),{'completed':True})

    def test_terminal_invalid_marker_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='tc250-tcc-observer-',dir='D:/Temp') as folder:
            path=Path(folder)/'completed.json';path.write_bytes(b'{')
            class Process:
                def poll(self):return 0
            with self.assertRaises(RuntimeError):wait_json(path,Process(),1)

    def test_terminal_missing_marker_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='tc250-tcc-observer-',dir='D:/Temp') as folder:
            class Process:
                def poll(self):return 101
            with self.assertRaises(RuntimeError):wait_json(Path(folder)/'missing.json',Process(),1)


if __name__=='__main__':unittest.main()
