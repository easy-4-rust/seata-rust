"""Reject host executables or mismatched compiler identity before GNU execution."""
import unittest
from tc250_gnu_artifact import verify_artifact


class GnuArtifact(unittest.TestCase):
    def test_elf64_little_endian_matching_compiler(self):
        verify_artifact(b'\x7fELF\x02\x01\x01\x00payload rustc version 1.85.0 (test)', '1.85')

    def test_host_binary_wrong_class_endianness_or_release_are_rejected(self):
        raw=b'\x7fELF\x02\x01\x01\x00payload rustc version 1.99.0 (test)'
        for bad in [b'MZ'+raw,raw.replace(b'ELF\x02',b'ELF\x01'),raw.replace(b'\x02\x01',b'\x02\x02'),raw.replace(b'1.99.0',b'1.85.0')]:
            with self.subTest(raw=bad),self.assertRaises(ValueError):verify_artifact(bad,'1.99')


if __name__=='__main__':unittest.main()
