"""Owned TLS 1.3 terminator with direct handshake evidence; backend stays loopback-only."""
import base64
import hashlib
import ipaddress
from pathlib import Path
import socket
import ssl
import threading
import time


class Frontend:
    def __init__(self,material,upstream,role,additional_clients=()):
        host,port=upstream.rsplit(':',1)
        if not ipaddress.ip_address(host).is_loopback or not 0<int(port)<65536:raise ValueError('Loopback backend required')
        self.upstream=(host,int(port));self.role=role;self.events=[];self.handshake_errors=[];self.errors=[]
        self.connections=0;self.streams=[];self.workers=[];self.closed=threading.Event();self.lock=threading.Lock()
        material=Path(material);self.expected_client=hashlib.sha256((material/'client.der').read_bytes()).hexdigest()
        self.expected_clients={self.expected_client,*[hashlib.sha256(cert).hexdigest() for cert in additional_clients]}
        self.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version=self.context.maximum_version=ssl.TLSVersion.TLSv1_3
        self.context.verify_mode=ssl.CERT_REQUIRED
        self.context.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert((material/'root.der').read_bytes()))
        cert=material/'server.pem';key=material/'server.key.pem'
        cert.write_text(ssl.DER_cert_to_PEM_cert((material/'server.der').read_bytes()),encoding='ascii')
        encoded=base64.b64encode((material/'server.key.der').read_bytes()).decode()
        key.write_text('-----BEGIN PRIVATE KEY-----\n'+'\n'.join(encoded[i:i+64] for i in range(0,len(encoded),64))+'\n-----END PRIVATE KEY-----\n',encoding='ascii')
        self.context.load_cert_chain(cert,key)
        self.listener=socket.socket();self.listener.bind(('127.0.0.1',0));self.listener.listen(16);self.listener.settimeout(.2)
        self.port=self.listener.getsockname()[1]
        self.thread=threading.Thread(target=self.accept,daemon=True);self.thread.start()

    def accept(self):
        while not self.closed.is_set():
            try:raw,_=self.listener.accept()
            except socket.timeout:continue
            except OSError:return
            with self.lock:self.connections+=1;number=self.connections;self.streams.append(raw)
            worker=threading.Thread(target=self.handle,args=(raw,number),daemon=True)
            self.workers.append(worker);worker.start()

    def handle(self,raw,number):
        stream=backend=None;children=[];row=None
        try:
            raw.settimeout(3)
            try:
                stream=self.context.wrap_socket(raw,server_side=True)
            except (ssl.SSLError,OSError) as error:
                self.handshake_errors.append(dict(connection=number,kind=type(error).__name__,reason=getattr(error,'reason',None),
                    verify_code=getattr(error,'verify_code',None),native_bytes_forwarded=0))
                return
            self.streams.append(stream)
            peer=hashlib.sha256(stream.getpeercert(binary_form=True)).hexdigest()
            if stream.version()!='TLSv1.3' or peer not in self.expected_clients:raise ValueError('Authenticated identity differs')
            backend=socket.create_connection(self.upstream,timeout=3);self.streams.append(backend)
            row=dict(role=self.role,connection=number,TLS=stream.version(),peer_sha256=peer,backend_client_port=backend.getsockname()[1],upstream_bytes=0,downstream_bytes=0,opened_qpc_ns=time.perf_counter_ns(),closed=False)
            self.events.append(row)
            stream.settimeout(.2);backend.settimeout(.2)
            done=threading.Event()

            def copy(source,target,counter):
                try:
                    while not self.closed.is_set() and not done.is_set():
                        try:data=source.recv(16384)
                        except socket.timeout:continue
                        if not data:return
                        target.sendall(data);row[counter]+=len(data)
                except (ConnectionError,ssl.SSLError,OSError):pass
                finally:done.set()

            children=[threading.Thread(target=copy,args=(stream,backend,'upstream_bytes'),daemon=True),threading.Thread(target=copy,args=(backend,stream,'downstream_bytes'),daemon=True)]
            for worker in children:worker.start()
            while not self.closed.is_set() and not done.wait(.1):pass
        except Exception as error:
            if not self.closed.is_set():self.errors.append(type(error).__name__)
        finally:
            for current in [stream,backend,raw]:
                if current:
                    try:current.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
                    current.close()
            for worker in children:worker.join(2)
            if row:row.update(closed=True,closed_qpc_ns=time.perf_counter_ns())

    def stop(self):
        self.closed.set();self.listener.close();self.thread.join(3)
        for stream in self.streams:
            try:stream.shutdown(socket.SHUT_RDWR)
            except OSError:pass
            stream.close()
        for worker in self.workers:worker.join(4)
        active=sum(worker.is_alive() for worker in self.workers)
        if self.thread.is_alive() or active or self.errors:raise RuntimeError('TLS terminator failed clean shutdown: '+str(self.errors))
        return dict(role=self.role,mutual_TLS=True,TLS='TLSv1.3',backend='loopback-only',expected_client_sha256=self.expected_client,
            expected_clients_sha256=sorted(self.expected_clients),
            accepted_connections=self.connections,sessions=self.events,handshake_errors=self.handshake_errors,stopped=True,active_handlers=active,active_writers=0)
