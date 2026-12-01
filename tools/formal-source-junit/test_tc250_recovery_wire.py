"""Recovery must prove a retryable refusal followed by success on the same host."""
import unittest
from tc250_recovery_wire import retry_then_success


class RetryThenSuccess(unittest.TestCase):
    def test_commit_and_rollback_keep_their_original_status_codes(self):
        self.assertEqual(retry_then_success([dict(status=6,sequence=10),dict(status=5,sequence=20)],'commit'),dict(refused=1,succeeded=1))
        self.assertEqual(retry_then_success([dict(status=9,sequence=10),dict(status=8,sequence=20)],'rollback'),dict(refused=1,succeeded=1))

    def test_success_alone_does_not_prove_checksum_refusal(self):
        with self.assertRaisesRegex(ValueError,'refusal and success'):retry_then_success([dict(status=5,sequence=20)],'commit')

    def test_wrong_direction_cannot_be_accepted(self):
        with self.assertRaisesRegex(ValueError,'status'):retry_then_success([dict(status=9,sequence=10),dict(status=5,sequence=20)],'commit')

    def test_refusal_after_success_cannot_prove_restore_order(self):
        with self.assertRaisesRegex(ValueError,'order'):retry_then_success([dict(status=5,sequence=10),dict(status=6,sequence=20)],'commit')


if __name__=='__main__':unittest.main()
