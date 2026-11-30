"""Ensure malformed ownership facts cannot reach the destructive database command."""
import json
from pathlib import Path
import tempfile
import unittest
from linux_xa_database_fault import restart_database


class DatabaseFaultGuardTests(unittest.TestCase):
    def reject(self,mutation):
        with tempfile.TemporaryDirectory(dir='D:/Temp',prefix='xa-database-guard-') as directory:
            base=Path(directory);case=base/'work/case';evidence=base/'evidence/case'
            case.mkdir(parents=True);evidence.mkdir(parents=True)
            states={role:dict(Id=role,Image='mysql-image',Config=dict(Labels={'seata.xa-linux.owner':'own'}),
                State=dict(Running=True,Pid=123),HostConfig=dict(NetworkMode='container:anchor')) for role in ['mysql','tc','client','anchor']}
            states['mysql']['Mounts']=[dict(Destination='/var/lib/mysql',Source=str(case.parent/'data'),RW=True)]
            (evidence.parent/'mysql-started.json').write_text(json.dumps(dict(Id='mysql')),encoding='utf-8')
            mutation(states)
            def forbidden(*args,**kwargs):raise RuntimeError('Guard allowed external command or checkpoint mutation')
            with self.assertRaises(AssertionError):
                restart_database(evidence,case,'case','crash','mysql','tc','client','anchor','own','mysql-image',
                    forbidden,lambda role:states[role],forbidden,forbidden,forbidden,None,'',forbidden)

    def test_foreign_owner_cannot_be_stopped(self):
        self.reject(lambda rows:rows['mysql']['Config']['Labels'].update({'seata.xa-linux.owner':'foreign'}))

    def test_replacement_container_cannot_be_stopped(self):
        self.reject(lambda rows:rows['mysql'].update(Id='replacement'))

    def test_wrong_data_directory_cannot_be_stopped(self):
        self.reject(lambda rows:rows['mysql']['Mounts'][0].update(Source='E:/unrelated-data'))

    def test_wrong_network_namespace_cannot_be_stopped(self):
        self.reject(lambda rows:rows['mysql']['HostConfig'].update(NetworkMode='container:foreign'))


if __name__=='__main__':
    unittest.main()
