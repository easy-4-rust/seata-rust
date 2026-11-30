"""Owned normal-host report loss proxy; reuse original dynamic fault correlation."""
import hashlib
import json
import socket
import sys
from rm_host_recovery_proxy import RecoveryWireProxy
from tcc_binding_runtime import ROOT

sys.path.insert(0,str(ROOT/'tools/formal-rm-java'))
from tcc_dynamic_proxy import DynamicRule


class TccReportLossProxy(RecoveryWireProxy):
    def __init__(self,evidence,port,upstream,mode="report_lost",hold_file=None,release_file=None):
        super().__init__(evidence,port,upstream)
        self.rule=DynamicRule(mode,hold_file,release_file)
        self.mode=mode
        self.tm_connections=set()
        self.fault_connections=set()

    def pump(self,number,source,target,to_tc):
        pending=bytearray()
        direction='sdk-to-tc' if to_tc else 'tc-to-sdk'
        try:
            while not self.closed.is_set():
                try:raw=source.recv(32768)
                except socket.timeout:continue
                if not raw:
                    if pending:raise RuntimeError('EOF within actual native frame')
                    self.record(event='eof',connection=number,direction=direction)
                    return
                pending.extend(raw)
                while len(pending)>=16:
                    length=int.from_bytes(pending[3:7],'big');head=int.from_bytes(pending[7:9],'big')
                    if pending[:2]!=b'\xda\xda' or pending[2] not in [1,2] or not 16<=head<=length<=65536 or pending[10:12]!=b'\x01\x00':
                        raise RuntimeError('Invalid actual native envelope')
                    if len(pending)<length:break
                    frame=bytes(pending[:length]);del pending[:length];body=frame[head:]
                    kind=int.from_bytes(body[:2],'big') if body else None
                    with self.lock:
                        if to_tc and kind==101:self.tm_connections.add(number)
                        tm=number in self.tm_connections
                    if tm:
                        action,sends,close='forward',[frame],False
                    else:
                        event,sends,close=self.rule.inspect('c2s' if to_tc else 's2c',number,frame)
                        action=event['action']
                    self.record(event='wire',connection=number,direction=direction,id=int.from_bytes(frame[12:16],'big',signed=True),
                        kind=frame[9],payload_type=kind,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest(),
                        action=action,delivery_count=len(sends))
                    for value in sends:target.sendall(value)
                    if close:
                        # 故障仅来自已关联的真实成功响应；先记录再关闭双向会话，不返回合成错误。
                        with self.lock:self.fault_connections.add(number)
                        self.record(event='report_response_lost',connection=number,id=int.from_bytes(frame[12:16],'big',signed=True))
                        for stream in [source,target]:
                            try:stream.shutdown(socket.SHUT_RDWR)
                            except OSError:pass
                        return
        except (OSError,RuntimeError,ValueError) as error:
            with self.lock:expected=number in self.fault_connections
            if not self.closed.is_set() and not expected:
                self.errors.append(repr(error))
                self.record(event='stream_error',connection=number,direction=direction,error_type=type(error).__name__,pending_bytes=len(pending))
        finally:
            try:target.shutdown(socket.SHUT_WR)
            except OSError:pass

    def close(self):
        if self.closed.is_set():return
        super().close()
        path=self.evidence/'proxy-result.json'
        value=json.loads(path.read_bytes())
        value.update(fault_injection=True,fault=self.mode,report_responses_dropped=self.rule.faults,
                     old_connections_closed=sorted(self.fault_connections),synthetic_responses=0)
        path.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
