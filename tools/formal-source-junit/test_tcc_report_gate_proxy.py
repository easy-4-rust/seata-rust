"""Real TCP gating test: the proxy must not invent the server rejection."""
import json
from pathlib import Path
import socket
import tempfile
import time
import unittest
from tcc_binding_runtime import ROOT
from tcc_report_gate_proxy import TccReportGateProxy


class ReportGateTransportTests(unittest.TestCase):
    def test_request_waits_for_release_and_original_success_response_is_not_changed(self):
        source=ROOT/'docs/phase-4/evidence/mysql-rm-host-tcc-dynamic/20261130_234010_135572b2/199-rollback-normal/proxy-events.json'
        rows=json.loads(source.read_bytes());report=next(r for r in rows if r.get('payload_type')==13)
        ack=next(r for r in rows if r.get('payload_type')==14 and r['connection']==report['connection'] and r['id']==report['id'])
        request,response=bytes.fromhex(report['frame_hex']),bytes.fromhex(ack['frame_hex'])
        with tempfile.TemporaryDirectory(prefix='seata-report-gate-',dir='D:/Temp') as folder,socket.socket() as upstream:
            folder=Path(folder);held=folder/'held.json';release=folder/'release'
            upstream.bind(('127.0.0.1',0));upstream.listen(1);upstream.settimeout(3)
            proxy=TccReportGateProxy(folder,0,upstream.getsockname()[1],held,release);proxy.start()
            try:
                with socket.create_connection(proxy.listener.getsockname(),timeout=3) as sdk:
                    backend,_=upstream.accept()
                    with backend:
                        sdk.sendall(request);backend.settimeout(.05)
                        with self.assertRaises(socket.timeout):backend.recv(1)
                        deadline=time.monotonic()+3
                        while not held.exists():
                            self.assertLess(time.monotonic(),deadline);time.sleep(.01)
                        self.assertEqual(json.loads(held.read_bytes())['frame_hex'],request.hex())
                        release.write_bytes(b'ready');backend.settimeout(3)
                        self.assertEqual(self.exact(backend,len(request)),request)
                        backend.sendall(response);self.assertEqual(self.exact(sdk,len(response)),response)
            finally:release.write_bytes(b'cleanup');proxy.close()
            value=json.loads((folder/'proxy-result.json').read_bytes())
            self.assertEqual(value['errors'],[]);self.assertFalse(value['fault_injection']);self.assertEqual(value['synthetic_responses'],0)
            observed=json.loads((folder/'report-response-observed.json').read_bytes())
            self.assertEqual(observed['frame_hex'],response.hex());self.assertEqual(observed['result'],1)

    @staticmethod
    def exact(stream,size):
        data=b''
        while len(data)<size:
            part=stream.recv(size-len(data))
            if not part:raise AssertionError('unexpected EOF')
            data+=part
        return data


if __name__=='__main__':unittest.main()
