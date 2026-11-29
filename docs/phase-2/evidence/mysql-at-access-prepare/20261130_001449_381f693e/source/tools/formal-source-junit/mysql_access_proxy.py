"""Record original command packets and original prepare/execute IDs; never translate SQL or replies."""
import hashlib
import socket
import threading
from mysql_batch_key_proxy import BatchKeyProxy


class AccessProxy(BatchKeyProxy):
    def __init__(self,*args):
        self.events=[]
        super().__init__(*args)

    def record(self,**row):
        with self.lock:
            row['sequence']=len(self.events)+1;self.events.append(row)
        return row

    def handle(self,client,number):
        server=None;forward=None;authenticated=threading.Event();state=dict(prepare=None,ids={})
        try:
            server=socket.create_connection(('127.0.0.1',self.upstream),timeout=5);server.settimeout(None)
            with self.lock:self.streams.extend([client,server])
            def send():
                try:
                    while not self.closed.is_set():
                        frame=self.packet(client);payload=frame[4:]
                        if authenticated.is_set() and payload:
                            code=payload[0];row=dict(connection=number,command=code,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest())
                            if code==0x16:
                                row['sql']=payload[1:].decode('utf-8');state['prepare']=row['sql']
                            if code in [0x17,0x19]:
                                row['statement_id']=int.from_bytes(payload[1:5],'little');row['prepared_sql']=state['ids'].get(row['statement_id'])
                            captured=self.record(**row)
                            server.sendall(frame)
                            with self.lock:captured['forwarded_sha256']=hashlib.sha256(frame).hexdigest()
                        else:server.sendall(frame)
                except (EOFError,OSError):pass
                except Exception as error:self.errors.append(str(error))
                finally:
                    try:server.shutdown(socket.SHUT_RDWR)
                    except OSError:pass
            forward=threading.Thread(target=send,daemon=True);forward.start()
            while not self.closed.is_set():
                frame=self.packet(server);payload=frame[4:]
                if not authenticated.is_set():
                    if payload and payload[0]==0:authenticated.set()
                elif state['prepare'] is not None:
                    sql=state['prepare'];state['prepare']=None
                    row=dict(connection=number,reply_to='prepare',sql=sql,frame_hex=frame.hex(),sha256=hashlib.sha256(frame).hexdigest())
                    if payload[0]==0:
                        identifier=int.from_bytes(payload[1:5],'little');state['ids'][identifier]=sql;row.update(statement_id=identifier,ok=True)
                    elif payload[0]==255:row.update(ok=False,error_code=int.from_bytes(payload[1:3],'little'))
                    else:raise RuntimeError('Unexpected actual prepare response')
                    self.record(**row)
                client.sendall(frame)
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
        result=super().stop();result['events']=self.events;return result
