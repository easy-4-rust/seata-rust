"""Owned single-request HTTP recorder; lose only the original completed response on release."""
import hashlib,json,os,socket,threading,time
from rm_host_process_proxy import client_pid

class HttpBusinessProxy:
    def __init__(self,out,port,server_port,lose_response):
        self.out=out;self.server_port=server_port;self.lose_response=lose_response
        self.listener=socket.socket();self.listener.bind(('127.0.0.1',port));self.listener.listen(4);self.listener.settimeout(.1)
        self.stop=threading.Event();self.release=threading.Event();self.response_ready=threading.Event();self.events=[];self.errors=[];self.connections=0
        self.thread=threading.Thread(target=self.run,daemon=True)
    def record(self,**row):
        row['sequence']=len(self.events)+1;row['monotonic_ns']=time.monotonic_ns();self.events.append(row)
        (self.out/'http-events.json').write_text(json.dumps(self.events,indent=2)+'\n',encoding='utf-8')
    def start(self):self.thread.start()
    def owner(self,local,remote):
        deadline=time.monotonic()+2
        while True:
            try:return client_pid(local,remote)
            except RuntimeError:
                if time.monotonic()>=deadline:raise
                time.sleep(.01)
    def message(self,socket_):
        raw=bytearray()
        while not raw.endswith(b'\r\n\r\n'):
            byte=socket_.recv(1)
            if not byte:raise RuntimeError('HTTP header truncated')
            raw.extend(byte)
            if len(raw)>65536:raise RuntimeError('HTTP header budget')
        fields=[line.split(b':',1) for line in bytes(raw).split(b'\r\n')[1:-2]]
        lengths=[int(value.strip()) for name,value in fields if name.lower()==b'content-length']
        if len(lengths)>1 or any(name.lower()==b'transfer-encoding' for name,value in fields):raise RuntimeError('Unsupported fixture HTTP framing')
        remaining=lengths[0] if lengths else 0
        if remaining<0 or remaining>65536:raise RuntimeError('HTTP body budget')
        while remaining:
            chunk=socket_.recv(remaining)
            if not chunk:raise RuntimeError('HTTP body truncated')
            raw.extend(chunk);remaining-=len(chunk)
        return bytes(raw)
    def run(self):
        try:
            while not self.stop.is_set():
                try:client,peer=self.listener.accept()
                except socket.timeout:continue
                except OSError:
                    if self.stop.is_set():break
                    raise
                self.connections+=1
                with client:
                    if self.connections!=1:raise RuntimeError('HTTP business request retried')
                    client.settimeout(120)
                    with socket.create_connection(('127.0.0.1',self.server_port),timeout=10) as upstream:
                        upstream.settimeout(120)
                        self.record(event='connected',client_pid=self.owner(peer[1],self.listener.getsockname()[1]),server_pid=self.owner(self.server_port,upstream.getsockname()[1]),proxy_pid=os.getpid(),owner_api='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL')
                        request=self.message(client);(self.out/'http-original-request.http').write_bytes(request)
                        self.record(event='request_forwarded',bytes=len(request),sha256=hashlib.sha256(request).hexdigest());upstream.sendall(request)
                        response=self.message(upstream);(self.out/'http-original-response.http').write_bytes(response)
                        self.record(event='response_received',bytes=len(response),sha256=hashlib.sha256(response).hexdigest());self.response_ready.set()
                        if not self.release.wait(120):raise RuntimeError('Original HTTP response release missing')
                        if not self.lose_response:client.sendall(response)
                        self.record(event='response_released',delivered_bytes=0 if self.lose_response else len(response),fault='lose_completed_response' if self.lose_response else None)
                        client.shutdown(socket.SHUT_WR)
        except Exception as error:
            self.errors.append(repr(error));self.record(event='error',error=repr(error));self.response_ready.set()
    def close(self):
        self.stop.set();self.release.set();self.listener.close();self.thread.join(timeout=5)
        if self.thread.is_alive():self.errors.append('Owned HTTP recorder did not stop')
        (self.out/'http-result.json').write_text(json.dumps(dict(connections=self.connections,field_translation=False,lose_response=self.lose_response,errors=self.errors),indent=2)+'\n',encoding='utf-8')
