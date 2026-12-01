"""Original 2.5 global_table admits at most 32 application-id characters."""
import unittest
from tc250_tcc_recovery import application_id


class ApplicationNames(unittest.TestCase):
    def names(self):return [application_id('20261201_095950_5bb58df1',version,policy,direction) for version in ['1.99','1.85'] for policy in ['delayed','immediate'] for direction in ['commit','rollback']]

    def test_all_original_matrix_names_fit_original_schema(self):
        self.assertTrue(all(0<len(name)<=32 for name in self.names()))

    def test_compact_names_still_distinguish_all_matrix_cells(self):
        self.assertEqual(len(set(self.names())),8)


if __name__=='__main__':unittest.main()
