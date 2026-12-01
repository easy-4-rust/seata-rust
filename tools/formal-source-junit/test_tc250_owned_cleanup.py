"""Cleanup must cover all owned containers and distinguish absence from observation failure."""
import unittest
from types import SimpleNamespace
from tc250_owned_service import remove_owned_containers


class OwnedCleanup(unittest.TestCase):
    def run_case(self,foreign=False,query_error=False):
        calls=[];saved=[]
        def inspect(name):return dict(Image='image',Config=dict(Labels={'seata.tc250.recovery.owner':'foreign' if foreign and name=='one' else 'owner'}))
        def command(label,argv,**kwargs):
            calls.append(argv)
            if argv[1]=='inspect':return SimpleNamespace(returncode=1,stdout=b'',stderr=b'backend unavailable' if query_error else b'Error: No such object')
            return SimpleNamespace(returncode=1 if argv[1]=='stop' and argv[-1]=='two' else 0,stdout=b'',stderr=b'')
        try:return remove_owned_containers([('one','image'),('two','image')],'owner',inspect,command,saved.append),calls,saved
        except ValueError as error:return error,calls,saved

    def test_failed_stop_does_not_skip_other_owned_container(self):
        result,calls,saved=self.run_case()
        self.assertEqual([row['name'] for row in result],['two','one'])
        self.assertTrue(all(row['removed'] for row in result))
        self.assertEqual(len([row for row in calls if row[1]=='rm']),2)

    def test_foreign_owner_is_not_deleted_and_other_cleanup_still_runs(self):
        result,calls,saved=self.run_case(foreign=True)
        self.assertIsInstance(result,ValueError)
        self.assertFalse(any(row[1]=='rm' and row[-1]=='one' for row in calls))
        self.assertTrue(any(row[1]=='rm' and row[-1]=='two' for row in calls))

    def test_observation_error_is_not_container_absence(self):
        result,calls,saved=self.run_case(query_error=True)
        self.assertIsInstance(result,ValueError)
        self.assertEqual(len(saved),2)
        self.assertFalse(any(row['removed'] for row in saved[-1]))


if __name__=='__main__':unittest.main()
