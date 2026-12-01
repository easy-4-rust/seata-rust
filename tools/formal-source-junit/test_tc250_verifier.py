"""A correct package name cannot excuse the wrong server on the actual wire."""
import unittest
from verify_tc250_matrix import original_server_versions


class OriginalServerVersions(unittest.TestCase):
    def test_original_version_on_all_identification_responses(self):
        self.assertEqual(original_server_versions([dict(code=102,identified=True,server_version='2.5.0'),dict(code=104,identified=True,server_version='2.5.0')]),2)

    def test_missing_identification_is_not_version_evidence(self):
        with self.assertRaisesRegex(ValueError,'identification'):original_server_versions([])

    def test_mixed_or_newer_server_is_rejected(self):
        for version in ['2.8.0','2.5.1','',None]:
            with self.assertRaisesRegex(ValueError,'2.5.0'):
                original_server_versions([dict(code=102,identified=True,server_version='2.5.0'),dict(code=104,identified=True,server_version=version)])

    def test_unidentified_connection_is_rejected(self):
        with self.assertRaisesRegex(ValueError,'identification'):
            original_server_versions([dict(code=102,identified=False,server_version='2.5.0')])


if __name__=='__main__':unittest.main()
