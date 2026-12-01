"""Checkpoint reuse must reject changed actual checker, positive or retained proof."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import tcc_load_matrix as matrix


class ResumeChecks(unittest.TestCase):
    def check(self,mutation=None):
        with tempfile.TemporaryDirectory(dir='D:/Temp') as temporary:
            audit=Path(temporary);positive={'version':'199','globals':5876};proof={'rejected':30}
            sources=[{'path':'tools/formal-source-junit/'+name,'sha256':'original'} for name in ['verify_tcc_load.py','tcc_load_controls.py']]
            checkpoint={'positive':positive.copy(),'proof':proof.copy(),'control_recheck':True}
            if mutation=='positive':checkpoint['positive']['globals']=1
            if mutation=='proof':checkpoint['proof']['rejected']=29
            if mutation=='unexecuted':checkpoint['control_recheck']=False
            def load(path):return sources if path.name=='post-runtime-sources.json' else checkpoint
            def sha(path):return 'altered' if mutation=='checker' and path.name=='verify_tcc_load.py' else 'original'
            with patch.object(matrix,'load',side_effect=load),patch.object(matrix,'sha',side_effect=sha),patch.object(matrix,'retained_controls',return_value=proof) as retained:
                result=matrix.resumed_controls(audit,audit/'packet',audit/'retained',positive,'199')
                retained.assert_called_once_with(audit/'packet',audit/'retained',False,False)
                return result

    def test_unchanged_actual_checkpoint_reuses_proof_without_repeating_transactions(self):
        self.assertEqual(self.check(),{'rejected':30})

    def test_changed_checker_cannot_reuse_completed_checkpoint(self):
        with self.assertRaisesRegex(ValueError,'checker changed'):self.check('checker')

    def test_changed_positive_cannot_reuse_completed_checkpoint(self):
        with self.assertRaisesRegex(ValueError,'positive changed'):self.check('positive')

    def test_changed_retained_proof_cannot_reuse_completed_checkpoint(self):
        with self.assertRaisesRegex(ValueError,'proof changed'):self.check('proof')

    def test_unexecuted_checkpoint_cannot_claim_recheck(self):
        with self.assertRaisesRegex(ValueError,'positive changed'):self.check('unexecuted')


if __name__=='__main__':unittest.main()
