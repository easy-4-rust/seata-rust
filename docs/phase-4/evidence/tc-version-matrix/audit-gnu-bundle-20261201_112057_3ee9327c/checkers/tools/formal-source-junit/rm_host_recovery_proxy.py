"""Transparent native recorder with per-connection EOF/reset evidence for owned host crashes."""
import hashlib
import socket
from java_writer_jdbc_profile_tc import ROOT, module

base=module('rm_host_recovery_proxy_base',ROOT/'tools/java-go-at-shared-lock/proxy.py')


class RecoveryWireProxy(base.WireProxy):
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
                    if pending[:2]!=b'\xda\xda' or pending[2] not in [1,2] or not 16<=head<=length<=8*1024*1024 or pending[10:12]!=b'\x01\x00':
                        raise RuntimeError('Invalid actual native envelope')
                    if len(pending)<length:break
                    frame=bytes(pending[:length]);del pending[:length];body=frame[head:]
                    self.record(event='wire',connection=number,direction=direction,id=int.from_bytes(frame[12:16],'big',signed=True),
                        kind=frame[9],payload_type=int.from_bytes(body[:2],'big') if body else None,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest())
                    hook=getattr(self,'before_forward',None)
                    if hook:hook(number,to_tc,frame)
                    target.sendall(frame)
                    hook=getattr(self,'after_forward',None)
                    if hook:hook(number,to_tc,frame)
        except (OSError,RuntimeError) as error:
            if not self.closed.is_set():
                self.errors.append(repr(error))
                self.record(event='stream_error',connection=number,direction=direction,error_type=type(error).__name__,
                    winerror=getattr(error,'winerror',None),pending_bytes=len(pending))
        finally:
            # 传递真实 FIN/断线，不让代理保持已关闭 SDK 的 TC 通道；不合成任何协议消息。
            try:target.shutdown(socket.SHUT_WR)
            except OSError:pass
