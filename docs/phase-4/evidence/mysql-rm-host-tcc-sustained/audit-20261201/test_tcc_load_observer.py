"""Bounded observation retries must preserve the same immutable input."""
import unittest
from unittest.mock import Mock, patch
from linux_tcc_load_observer import read_snapshot


class SnapshotTests(unittest.TestCase):
    def test_permission_retry_reads_the_same_snapshot(self):
        path=Mock();path.read_bytes.side_effect=[PermissionError('sharing'),b'{"round":193}'];events=[]
        with patch('linux_tcc_load_observer.time.sleep'):
            result=read_snapshot(path,lambda:True,5,lambda p,n,e:events.append((p,n,type(e))))
        self.assertEqual(result,{'round':193});self.assertEqual(path.read_bytes.call_count,2);self.assertEqual(events,[(path,1,PermissionError)])

    def test_missing_and_incomplete_snapshot_remain_observations(self):
        path=Mock();path.read_bytes.side_effect=[FileNotFoundError(),b'{',b'{"round":0}']
        with patch('linux_tcc_load_observer.time.sleep'):self.assertEqual(read_snapshot(path,lambda:True),{'round':0})
        self.assertEqual(path.read_bytes.call_count,3)

    def test_permanent_permission_failure_is_bounded(self):
        path=Mock();path.read_bytes.side_effect=PermissionError('sharing')
        with self.assertRaisesRegex(RuntimeError,'observation deadline'):read_snapshot(path,lambda:True,0)
        self.assertEqual(path.read_bytes.call_count,1)

    def test_stopped_producer_cannot_be_replaced_by_a_retry(self):
        path=Mock();path.read_bytes.side_effect=PermissionError('sharing')
        with self.assertRaisesRegex(RuntimeError,'observation deadline'):read_snapshot(path,lambda:False,20)
        self.assertEqual(path.read_bytes.call_count,1)

    def test_unrelated_io_error_is_not_retried(self):
        path=Mock();path.read_bytes.side_effect=OSError('disk failure')
        with self.assertRaisesRegex(OSError,'disk failure'):read_snapshot(path,lambda:True)
        self.assertEqual(path.read_bytes.call_count,1)


if __name__=='__main__':unittest.main()
