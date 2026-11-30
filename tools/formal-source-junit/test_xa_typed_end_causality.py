"""Parser controls for actual stale-response shapes, not live TC transaction evidence."""
import json
from pathlib import Path
import tempfile
import unittest
from validate_linux_xa_end_trace import FIELDS, verify_case


class EndCausalityTests(unittest.TestCase):
    def run_trace(self,frames,protocol=False):
        observation=dict(kind='observed',xid='original:xid',status='Rollbacked',status_code=11,
            result_code=1,exception_code=0,message=None)
        metrics=dict.fromkeys(FIELDS,0);metrics['observed']=1
        if protocol:
            observation=dict(kind='protocol_failure',xid='original:xid',operation='Rollback',
                request_id=4,source_unknown=True,may_have_effect=True,reason='invalid protocol response')
            metrics=dict.fromkeys(FIELDS,0);metrics['unknown']=1;metrics['protocol_errors']=1
        value=dict(schema_version=1,operation='Rollback',xid='original:xid',request_timeout_ms=5000,
            elapsed_ms=3000,observation=observation,metrics_before=dict.fromkeys(FIELDS,0),
            metrics_after=metrics,opposite_metrics=dict.fromkeys(FIELDS,0))
        with tempfile.TemporaryDirectory(dir='D:/Temp',prefix='xa-end-causality-') as work:
            case=Path(work);proof=case/'observations/proof';proof.mkdir(parents=True)
            (proof/'original-java-xa-end-result.json').write_text(json.dumps(value),encoding='utf-8')
            return verify_case(case,frames,'Rollback','original:xid',5000)

    @staticmethod
    def frame(code,sequence,connection=1):
        return dict(code=code,sequence=sequence,connection=('TM',connection),id=4,
            xid='original:xid',result=1,error=0,status=11,message='')

    def test_response_before_end_cannot_poison_the_new_call(self):
        self.assertEqual(self.run_trace([self.frame(8,90),self.frame(9,100),self.frame(10,110)]),'observed')

    def test_wrong_first_response_cannot_be_replaced_by_later_correct_one(self):
        frames=[self.frame(9,100),self.frame(8,105),self.frame(10,110)]
        with self.assertRaisesRegex(ValueError,'wrong response type'):self.run_trace(frames)
        self.assertEqual(self.run_trace(frames,protocol=True),'protocol_failure')

    def test_reconnected_same_id_cannot_supply_authoritative_result(self):
        frames=[self.frame(9,100),self.frame(101,105,2),self.frame(10,110,2)]
        with self.assertRaisesRegex(ValueError,'Uncorrelated late'):self.run_trace(frames)

    def test_protocol_failure_keeps_original_error_before_reconnected_late_reply(self):
        frames=[self.frame(9,100),self.frame(8,103),self.frame(101,105,2),self.frame(10,110,2)]
        self.assertEqual(self.run_trace(frames,protocol=True),'protocol_failure')


if __name__=='__main__':
    unittest.main()
