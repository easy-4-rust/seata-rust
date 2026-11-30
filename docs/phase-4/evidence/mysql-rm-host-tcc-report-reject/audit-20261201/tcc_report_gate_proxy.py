"""Hold one original Registered request; responses remain transparent."""
import hashlib
import json
import time
from rm_host_recovery_proxy import RecoveryWireProxy
from verify_tcc_host import wire


class TccReportGateProxy(RecoveryWireProxy):
    def __init__(self,evidence,port,upstream,held_file,release_file):
        for path in [held_file,release_file]:
            if path.resolve().drive.upper() not in ['D:','E:']:raise ValueError('Owned gate must stay on development drives')
        super().__init__(evidence,port,upstream)
        self.held_file,self.release_file=held_file,release_file
        self.report_key=None

    def record(self,**row):
        if row.get('event')=='wire':row.update(action='forward',delivery_count=1)
        super().record(**row)

    @staticmethod
    def decoded(number,frame):
        head=int.from_bytes(frame[7:9],'big');body=frame[head:]
        return wire.decode(dict(connection=number,sequence=0,id=int.from_bytes(frame[12:16],'big',signed=True),kind=frame[9],payload_type=int.from_bytes(body[:2],'big') if body else None,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest()))

    def before_forward(self,number,to_tc,frame):
        head=int.from_bytes(frame[7:9],'big')
        if not to_tc or frame[head:head+2]!=b'\x00\x0d':return
        decoded=self.decoded(number,frame)
        if decoded['status']!=1 or decoded['branch_type']!=1:raise RuntimeError('Gate requires original Registered TCC report')
        with self.lock:
            if self.report_key is not None:return
            self.report_key=(number,decoded['id'])
        row=dict(connection=number,request_id=decoded['id'],frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest(),xid=decoded['xid'],branch_id=str(decoded['branch_id']),application_data=decoded['application_data'])
        temp=self.held_file.with_suffix('.tmp');temp.write_text(json.dumps(row,indent=2)+'\n',encoding='utf-8');temp.replace(self.held_file)
        deadline=time.monotonic()+20
        while not self.release_file.exists():
            if self.closed.is_set() or time.monotonic()>deadline:raise RuntimeError('Owned request gate was not released')
            time.sleep(.01)
        self.record(event='request_gate_released',connection=number,id=decoded['id'])

    def after_forward(self,number,to_tc,frame):
        if to_tc:return
        head=int.from_bytes(frame[7:9],'big')
        if frame[head:head+2]!=b'\x00\x0e':return
        decoded=self.decoded(number,frame)
        if (number,decoded['id'])!=self.report_key:return
        row=dict(connection=number,request_id=decoded['id'],frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest(),result=decoded['result'],error=decoded['error'])
        path=self.evidence/'report-response-observed.json'
        path.write_text(json.dumps(row,indent=2)+'\n',encoding='utf-8')

    def close(self):
        if self.closed.is_set():return
        if not self.release_file.exists():self.release_file.write_bytes(b'cleanup-release')
        super().close()
        path=self.evidence/'proxy-result.json';row=json.loads(path.read_bytes())
        row.update(synthetic_responses=0,request_gating=True,requests_gated=int(self.report_key is not None))
        path.write_text(json.dumps(row,indent=2)+'\n',encoding='utf-8')
