"""Native empty-body heartbeats are valid frames and must not become XA messages."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from validate_xa_java_faults import frames


def heartbeat(kind):
    raw=b'\xda\xda\x01'+struct.pack('>IHB',16,16,kind)+b'\x01\x00'+struct.pack('>i',7)
    return dict(event='frame',frame_hex=raw.hex(),kind=None,request_type=kind,request_id=7)


class NativeHeartbeatParserTests(unittest.TestCase):
    def parse(self,events):
        with tempfile.TemporaryDirectory(prefix='xa-native-heartbeat-',dir='D:/Temp') as directory:
            path=Path(directory)/'frames.jsonl'
            path.write_text('\n'.join(json.dumps(row) for row in [*events,dict(event='summary',succeeded=True,errors=[])])+'\n',encoding='utf-8')
            return frames(path)

    def test_ping_and_pong_are_retained_in_events_without_becoming_business_messages(self):
        business,summary,events=self.parse([heartbeat(3),heartbeat(4)])
        self.assertEqual(business,[])
        self.assertTrue(summary['succeeded'])
        self.assertEqual(len(events),3)

    def test_empty_body_business_request_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'Invalid original bodyless heartbeat'):
            self.parse([heartbeat(0)])

    def test_heartbeat_metadata_cannot_disagree_with_the_original_header(self):
        row=heartbeat(3);row['request_type']=4
        with self.assertRaisesRegex(ValueError,'Original message correlation changed'):
            self.parse([row])

    def test_heartbeat_cannot_claim_a_transaction_payload(self):
        row=heartbeat(3);row['kind']=3
        with self.assertRaisesRegex(ValueError,'Invalid original bodyless heartbeat'):
            self.parse([row])


if __name__=='__main__':
    unittest.main()
