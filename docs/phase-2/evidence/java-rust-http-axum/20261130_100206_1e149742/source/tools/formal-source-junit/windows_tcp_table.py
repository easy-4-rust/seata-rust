"""Read only scoped IPv4 rows using the documented Windows IP Helper API."""
import ctypes,os,socket,struct
from ctypes import wintypes
NAMES={1:'Closed',2:'Listen',3:'SynSent',4:'SynReceived',5:'Established',6:'FinWait1',7:'FinWait2',
       8:'CloseWait',9:'Closing',10:'LastAck',11:'TimeWait',12:'DeleteTCB'}


def tcp_rows(pid=None,local_port=None,remote_port=None,state=None):
    assert os.name=='nt' and (pid is not None or (local_port is not None and remote_port is not None))
    api=ctypes.WinDLL('iphlpapi.dll').GetExtendedTcpTable
    api.argtypes=[ctypes.c_void_p,ctypes.POINTER(wintypes.DWORD),wintypes.BOOL,wintypes.ULONG,ctypes.c_int,wintypes.ULONG]
    api.restype=wintypes.DWORD
    size=wintypes.DWORD(0);status=api(None,ctypes.byref(size),False,2,5,0)
    assert status in [0,122],status
    for _ in range(5):
        assert 4<=size.value<=16*1024*1024
        buffer=ctypes.create_string_buffer(size.value)
        status=api(buffer,ctypes.byref(size),False,2,5,0)
        if status==122:continue
        assert status==0,status
        raw=buffer.raw[:size.value];count,=struct.unpack_from('<I',raw)
        assert 4+count*24<=len(raw)
        result=[]
        for i in range(count):
            st,local,lp,remote,rp,owner=struct.unpack_from('<6I',raw,4+i*24)
            lp=socket.ntohs(lp&65535);rp=socket.ntohs(rp&65535)
            if pid is not None and owner!=pid:continue
            if local_port is not None and lp!=local_port:continue
            if remote_port is not None and rp!=remote_port:continue
            if state is not None and st!=state:continue
            result.append(dict(LocalAddress=socket.inet_ntoa(struct.pack('<I',local)),LocalPort=lp,
                RemoteAddress=socket.inet_ntoa(struct.pack('<I',remote)),RemotePort=rp,
                State=st,StateName=NAMES.get(st,'Unknown'),OwningProcess=owner))
        return result
    raise RuntimeError('TCP table changed beyond bounded size retries')
