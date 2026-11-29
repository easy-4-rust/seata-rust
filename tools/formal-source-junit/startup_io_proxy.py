"""Hold one original TM reply while the normal Linux host is still starting."""
import hashlib,json,threading
from rm_host_recovery_proxy import RecoveryWireProxy


class StartupIoProxy(RecoveryWireProxy):
    def __init__(self,*args):
        super().__init__(*args)
        self.armed=False;self.held=None;self.held_ready=threading.Event();self.released=threading.Event()
    def arm(self):
        assert not self.armed and self.held is None
        self.armed=True
    def before_forward(self,connection,to_tc,frame):
        head=int.from_bytes(frame[7:9],'big')
        code=int.from_bytes(frame[head:head+2],'big') if len(frame)>head else None
        if to_tc or code!=102 or not self.armed:return
        with self.lock:
            if self.held is not None:return
            self.held=dict(connection=connection,request_id=int.from_bytes(frame[12:16],'big',signed=True),
                sha256=hashlib.sha256(frame).hexdigest(),frame_hex=frame.hex())
        self.record(event='tm_reply_held',**self.held)
        self.held_ready.set()
        if not self.released.wait(50):raise RuntimeError('original TM reply gate expired')
    def release_tm(self,linux_unix_millis):
        assert self.held is not None and not self.released.is_set()
        self.record(event='tm_reply_released',linux_unix_millis=linux_unix_millis,**self.held)
        self.released.set()
    def after_forward(self,connection,to_tc,frame):
        if not to_tc and self.held and connection==self.held['connection'] and hashlib.sha256(frame).hexdigest()==self.held['sha256']:
            self.record(event='tm_reply_forwarded',connection=connection,sha256=self.held['sha256'])
    def close(self):
        self.released.set()
        super().close()
        p=self.evidence/'proxy-result.json';value=json.loads(p.read_text());value['fault_injection']=True
        value['fault_scope']='hold one original TM registration reply';p.write_text(json.dumps(value,indent=2))
