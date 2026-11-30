"""Real local file observer tests; these do not certify native-host lifecycle."""
import unittest,uuid
from pathlib import Path
from linux_host_log_rotation import RotationObserver


class RotationObserverTests(unittest.TestCase):
    def fixture(self):
        root=Path('D:/Temp')/('seata-rotation-observer-unit-'+uuid.uuid4().hex);root.mkdir()
        source=root/'source';archive=root/'archive'
        observer=RotationObserver(source,archive)
        observer.stopping.set();observer.thread.join(5);self.assertFalse(observer.thread.is_alive())
        source.mkdir()
        return source,archive,observer

    def test_only_closed_original_files_are_archived_before_terminal_observation(self):
        source,archive,observer=self.fixture()
        for n in [1,2,3]:(source/f'segment-{n:020}.jsonl').write_bytes(f'{{"id":{n}}}\n'.encode())
        observer.capture()
        self.assertEqual(sorted(observer.segments),[f'segment-{n:020}.jsonl' for n in [1,2]])
        self.assertEqual((archive/'segment-00000000000000000001.jsonl').read_bytes(),b'{"id":1}\n')
        (source/'segment-00000000000000000001.jsonl').unlink()
        observer.capture();self.assertEqual(len(observer.segments),2)
        manifest=observer.stop();self.assertIsNone(manifest['retained']);self.assertFalse(manifest['terminal_capture_after_native_exit'])

    def test_changed_closed_segment_is_rejected_without_replacing_archive(self):
        source,archive,observer=self.fixture()
        first=source/'segment-00000000000000000001.jsonl';first.write_bytes(b'original\n')
        (source/'segment-00000000000000000002.jsonl').write_bytes(b'active')
        observer.capture();first.write_bytes(b'changed\n')
        with self.assertRaisesRegex(AssertionError,'closed original segment changed'):observer.capture()
        self.assertEqual((archive/first.name).read_bytes(),b'original\n');observer.stop()

    def test_unbounded_or_unrecognized_files_fail_closed(self):
        source,_,observer=self.fixture()
        (source/'unexpected').write_bytes(b'foreign')
        with self.assertRaises(AssertionError):observer.capture()
        observer.stop()


if __name__=='__main__':unittest.main()
