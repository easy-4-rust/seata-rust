"""Real TCP transport checks using preserved native frames, not a TC acceptance."""
import json
from pathlib import Path
import socket
import tempfile
import unittest
from tcc_report_loss_proxy import TccReportLossProxy
from tcc_binding_runtime import ROOT


class ReportLossTransportTests(unittest.TestCase):
    def test_success_response_is_lost_once_and_next_connection_forwards_original_bytes(self):
        source=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-dynamic/20261130_234010_135572b2/199-rollback-normal/proxy-events.json'
        rows=json.loads(source.read_bytes())
        report=next(r for r in rows if r.get('direction')=='sdk-to-tc' and r.get('payload_type')==13)
        ack=next(r for r in rows if r.get('direction')=='tc-to-sdk' and r.get('payload_type')==14 and r['connection']==report['connection'] and r['id']==report['id'])
        request,response=bytes.fromhex(report['frame_hex']),bytes.fromhex(ack['frame_hex'])
        with tempfile.TemporaryDirectory(prefix='seata-report-loss-',dir='D:/Temp') as folder, socket.socket() as upstream:
            upstream.bind(('127.0.0.1',0));upstream.listen(2);upstream.settimeout(3)
            proxy=TccReportLossProxy(Path(folder),0,upstream.getsockname()[1]);proxy.start()
            try:
                for attempt in range(2):
                    with socket.create_connection(proxy.listener.getsockname(),timeout=3) as sdk:
                        backend,_=upstream.accept()
                        with backend:
                            backend.settimeout(3)
                            # 分割请求头与响应体，必须等待完整真实帧后才能故障注入。
                            sdk.sendall(request[:9]);sdk.sendall(request[9:])
                            self.assertEqual(self.exact(backend,len(request)),request)
                            backend.sendall(response[:17]);backend.sendall(response[17:])
                            if attempt==0:
                                self.assertEqual(sdk.recv(1),b'', 'successful report response must be dropped, not delivered')
                                self.assertEqual(backend.recv(1),b'', 'old upstream session must close too')
                            else:
                                self.assertEqual(self.exact(sdk,len(response)),response)
            finally:
                proxy.close()
            result=json.loads((Path(folder)/'proxy-result.json').read_bytes())
            self.assertEqual(result['errors'],[])
            self.assertTrue(result['fault_injection'])
            events=json.loads((Path(folder)/'proxy-events.json').read_bytes())
            acks=[r for r in events if r.get('payload_type')==14]
            self.assertEqual([r['delivery_count'] for r in acks],[0,1])
            self.assertEqual([r['action'] for r in acks],['drop_and_close','forward'])
            self.assertEqual([r['frame_hex'] for r in acks],[response.hex(),response.hex()])
            self.assertEqual(result['report_responses_dropped'],1)

    def test_cancel_response_is_held_until_explicit_release(self):
        import time
        source=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-dynamic/20261130_234010_135572b2/199-rollback-normal/proxy-events.json'
        rows=json.loads(source.read_bytes());report=next(r for r in rows if r.get('payload_type')==13)
        ack=next(r for r in rows if r.get('payload_type')==14 and r['connection']==report['connection'] and r['id']==report['id'])
        with tempfile.TemporaryDirectory(prefix='seata-report-cancel-',dir='D:/Temp') as folder,socket.socket() as upstream:
            folder=Path(folder);held=folder/'held.json';release=folder/'release'
            upstream.bind(('127.0.0.1',0));upstream.listen(1);upstream.settimeout(3)
            proxy=TccReportLossProxy(folder,0,upstream.getsockname()[1],mode='report_cancel',hold_file=held,release_file=release);proxy.start()
            try:
                with socket.create_connection(proxy.listener.getsockname(),timeout=3) as sdk:
                    backend,_=upstream.accept()
                    with backend:
                        request=bytes.fromhex(report['frame_hex']);response=bytes.fromhex(ack['frame_hex'])
                        sdk.sendall(request);self.assertEqual(self.exact(backend,len(request)),request);backend.sendall(response)
                        deadline=time.monotonic()+3
                        while not held.exists():
                            self.assertLess(time.monotonic(),deadline);time.sleep(.01)
                        self.assertEqual(json.loads(held.read_bytes())['frame_hex'],response.hex())
                        sdk.settimeout(.05)
                        with self.assertRaises(socket.timeout):sdk.recv(1)
                        release.write_bytes(b'cancel-observed');sdk.settimeout(3);self.assertEqual(sdk.recv(1),b'')
            finally:
                release.write_bytes(b'cleanup-release');proxy.close()
            result=json.loads((folder/'proxy-result.json').read_bytes())
            self.assertEqual(result['errors'],[]);self.assertEqual(result['fault'],'report_cancel');self.assertEqual(result['report_responses_dropped'],1)

    @staticmethod
    def exact(stream,size):
        data=b''
        while len(data)<size:
            part=stream.recv(size-len(data))
            if not part:raise AssertionError('unexpected EOF')
            data+=part
        return data


if __name__=='__main__':unittest.main()
