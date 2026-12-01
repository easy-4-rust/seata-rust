"""Prepared native XID must retain all independent MySQL components."""
import unittest
from tc250_xa_identity import verify_prepared


class PreparedIdentity(unittest.TestCase):
    def test_original_native_components(self):
        verify_prepared(b'9752\t3\t2\t0x613a312d37\n','a:1',7)

    def test_gtrid_length_is_utf8_bytes(self):
        verify_prepared(b'9752\t4\t2\t0xe4b8ad312d37\n','中1',7)

    def test_each_component_and_duplicate_are_rejected(self):
        good=b'9752\t3\t2\t0x613a312d37'
        for bad in [good.replace(b'9752',b'9753'),good.replace(b'\t3\t',b'\t2\t'),good.replace(b'\t2\t',b'\t3\t'),good.replace(b'2d37',b'2d38'),good+b'\n'+good,b'']:
            with self.subTest(raw=bad),self.assertRaises(ValueError):verify_prepared(bad,'a:1',7)


if __name__=='__main__':unittest.main()
