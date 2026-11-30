"""Actual loopback endpoints cross-check native row layout and network byte order."""
import os,socket,time,unittest
from windows_tcp_table import tcp_rows


class NativeTcpTable(unittest.TestCase):
    def test_owned_pair_and_active_close(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(1)
            with socket.create_connection(listener.getsockname()) as client:
                peer,_=listener.accept()
                try:
                    local=client.getsockname()[1];remote=listener.getsockname()[1]
                    row,=tcp_rows(pid=os.getpid(),local_port=local,remote_port=remote,state=5)
                    self.assertEqual((row['LocalAddress'],row['RemoteAddress']),('127.0.0.1','127.0.0.1'))
                    self.assertEqual(row['StateName'],'Established')
                    self.assertEqual(tcp_rows(pid=os.getpid()+1,local_port=local,remote_port=remote),[])
                    client.shutdown(socket.SHUT_WR);self.assertEqual(peer.recv(1),b'')
                    peer.shutdown(socket.SHUT_WR);self.assertEqual(client.recv(1),b'')
                finally:peer.close()
            deadline=time.monotonic()+3
            while not tcp_rows(local_port=local,remote_port=remote,state=11):
                self.assertLess(time.monotonic(),deadline);time.sleep(.01)


if __name__=='__main__':unittest.main()
