"""Verify the actual ELF class, endianness and embedded Rust release."""
from verify_tc250_matrix import need


def verify_artifact(raw,version):
    need(version in ['1.99','1.85'] and raw[:7]==b'\x7fELF\x02\x01\x01','TC250 GNU requires actual ELF64 little-endian executable')
    need(('rustc version '+version+'.0 (').encode() in raw,'TC250 GNU executable compiler release differs')
