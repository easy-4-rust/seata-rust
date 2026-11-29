"""Explicit larger observation budgets remain finite; legacy limits are preserved."""
import tempfile,unittest
from pathlib import Path
from test_proxy import proxy,frame,callback


class LoadBudgets(unittest.TestCase):
    def test_default_callback_cap_and_explicit_larger_cap(self):
        for configured,accepted in [(256,256),(300,300)]:
            rule=proxy.CallbackRule('basic',maximum_callbacks=configured)
            rule.inspect('c2s',1,frame(103,0,1))
            for request in range(accepted):
                raw=callback(request_id=request)
                self.assertEqual(rule.inspect('s2c',1,raw)[1],[raw])
            with self.assertRaises(ValueError):rule.inspect('s2c',1,callback(request_id=accepted))
        self.assertEqual(proxy.CallbackRule('basic').maximum_callbacks,256)

    def test_invalid_callback_budget(self):
        for count in [0,65537]:
            with self.assertRaises(ValueError):proxy.CallbackRule('basic',maximum_callbacks=count)

    def test_event_and_byte_budgets_are_both_enforced(self):
        with tempfile.TemporaryDirectory(dir='D:/Temp') as work:
            sink=proxy.Sink(Path(work)/'events.jsonl',max_events=3,max_raw_bytes=65536)
            try:
                sink.emit(dict(event='frame',frame_hex='00'*65536))
                with self.assertRaises(ValueError):sink.emit(dict(event='frame',frame_hex='00'))
                sink.emit(dict(event='summary'));sink.emit(dict(event='final'))
                with self.assertRaises(ValueError):sink.emit(dict(event='extra'))
            finally:sink.close()


if __name__=='__main__':unittest.main()
