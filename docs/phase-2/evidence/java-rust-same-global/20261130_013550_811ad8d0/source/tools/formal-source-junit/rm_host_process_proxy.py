"""Transparent recovery recorder with real Windows kernel ownership of SDK loopback sockets."""
import ctypes
from ctypes import wintypes
import socket
from rm_host_recovery_proxy import RecoveryWireProxy


class TcpOwnerRow(ctypes.Structure):
    _fields_=[(name,wintypes.DWORD) for name in ['state','local_address','local_port','remote_address','remote_port','pid']]


def client_pid(local_port, remote_port):
    query=ctypes.WinDLL('iphlpapi.dll').GetExtendedTcpTable
    query.argtypes=[ctypes.c_void_p,ctypes.POINTER(wintypes.DWORD),wintypes.BOOL,wintypes.ULONG,ctypes.c_int,wintypes.ULONG]
    query.restype=wintypes.DWORD
    size=wintypes.DWORD()
    if query(None,ctypes.byref(size),False,socket.AF_INET,5,0)!=122:
        raise RuntimeError('Cannot size owned IPv4 TCP table')
    loopback=int.from_bytes(socket.inet_aton('127.0.0.1'),'little')
    for _ in range(4):
        buffer=ctypes.create_string_buffer(size.value)
        code=query(buffer,ctypes.byref(size),False,socket.AF_INET,5,0)
        if code==122:continue
        if code!=0:raise RuntimeError('Cannot read owned IPv4 TCP table')
        count=wintypes.DWORD.from_buffer(buffer).value;offset=ctypes.sizeof(wintypes.DWORD)
        if offset+count*ctypes.sizeof(TcpOwnerRow)>len(buffer):raise RuntimeError('Invalid native TCP table bounds')
        owners=[]
        for index in range(count):
            row=TcpOwnerRow.from_buffer_copy(buffer,offset+index*ctypes.sizeof(TcpOwnerRow))
            if row.state==5 and row.local_address==row.remote_address==loopback and socket.ntohs(row.local_port&65535)==local_port and socket.ntohs(row.remote_port&65535)==remote_port:
                owners.append(row.pid)
        if len(owners)!=1 or owners[0]==0:raise RuntimeError('Accepted SDK socket has no unique live process owner')
        return owners[0]
    raise RuntimeError('Owned IPv4 TCP table changed beyond bounded retry')


class ProcessWireProxy(RecoveryWireProxy):
    def record(self,**row):
        if row['event']=='connected':
            row['client_pid']=client_pid(row['client_port'],self.listener.getsockname()[1])
            row['owner_api']='GetExtendedTcpTable/TCP_TABLE_OWNER_PID_ALL'
        super().record(**row)
