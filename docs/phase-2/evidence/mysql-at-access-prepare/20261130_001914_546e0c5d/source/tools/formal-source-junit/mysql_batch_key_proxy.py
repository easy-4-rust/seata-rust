"""Transparent owned MySQL packet barrier before the actual generated-key snapshot PREPARE."""
import hashlib
import socket
import threading
from java_writer_jdbc_profile_tc import need,save


class BatchKeyProxy:
    def __init__(self,listen_port,upstream_port):
        self.upstream=upstream_port;self.closed=threading.Event();self.lock=threading.Lock()
        self.gate=threading.Event();self.gate.set();self.armed=None;self.captures=[];self.errors=[];self.streams=[];self.workers=[]
        self.connections=0;self.listener=socket.socket();self.listener.bind(('127.0.0.1',listen_port));self.listener.listen(32);self.listener.settimeout(.2)
        self.thread=threading.Thread(target=self.accept,daemon=True);self.thread.start()

    def arm(self,folder,id):
        with self.lock:
            need(self.gate.is_set(),'Previous batch barrier not released')
            self.armed=(folder,id);self.gate.clear()

    def release(self):
        self.gate.set()

    @staticmethod
    def packet(peer):
        def receive(size):
            result=bytearray()
            while len(result)<size:
                part=peer.recv(size-len(result))
                if not part:raise EOFError
                result.extend(part)
            return bytes(result)
        header=receive(4);length=int.from_bytes(header[:3],'little')
        need(length<=1048576,'Owned MySQL packet budget')
        return header+receive(length)

    def accept(self):
        while not self.closed.is_set():
            try:client,_=self.listener.accept()
            except socket.timeout:continue
            except OSError:return
            with self.lock:
                self.connections+=1;number=self.connections
                if number>8192:client.close();self.errors.append('connection budget');continue
            worker=threading.Thread(target=self.handle,args=(client,number),daemon=True)
            self.workers.append(worker);worker.start()

    def handle(self,client,number):
        server=None;forward=None
        try:
            server=socket.create_connection(('127.0.0.1',self.upstream),timeout=5);server.settimeout(None)
            with self.lock:self.streams.extend([client,server])
            def send():
                try:
                    while not self.closed.is_set():
                        frame=self.packet(client);payload=frame[4:];selected=None
                        with self.lock:
                            if self.armed and payload.startswith(b'\x16SELECT `id` FROM `auto_items` WHERE `id` >= ? ORDER BY `id` LIMIT 1025'):
                                selected=self.armed;self.armed=None
                        if selected:
                            folder,id=selected
                            capture=dict(id=id,connection=number,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest(),
                                stage='original INSERT completed; generated-key PREPARE not yet forwarded',field_translation=False)
                            self.captures.append(capture);save(folder/(id+'.mysql-held.json'),capture)
                            need(self.gate.wait(timeout=20),'Owned batch barrier deadline')
                        server.sendall(frame)
                        if selected:
                            capture['forwarded_sha256']=hashlib.sha256(frame).hexdigest()
                            capture['forwarded_once']=True
                            save(folder/(id+'.mysql-held.json'),capture)
                except (EOFError,OSError):pass
                except Exception as error:self.errors.append(str(error))
                finally:
                    try:server.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
            forward=threading.Thread(target=send,daemon=True);forward.start()
            while not self.closed.is_set():
                frame=self.packet(server);client.sendall(frame)
        except (EOFError,OSError):pass
        except Exception as error:self.errors.append(str(error))
        finally:
            for stream in [client,server]:
                if stream:
                    try:stream.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
                    stream.close()
            if forward:forward.join(timeout=3)

    def stop(self):
        self.closed.set();self.release();self.listener.close()
        for stream in self.streams:
            try:stream.shutdown(socket.SHUT_RDWR)
            except OSError:pass
        self.thread.join(timeout=3)
        for worker in self.workers:worker.join(timeout=3)
        return dict(connections=self.connections,captures=self.captures,errors=self.errors,field_translation=False,
            active_handlers=sum(t.is_alive() for t in self.workers),stopped=not self.thread.is_alive())
