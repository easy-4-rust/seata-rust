"""Actual original Java cleanup frame, signed short codec and hostile envelope cases."""
import copy
import hashlib
from pathlib import Path
import unittest
from java_writer_jdbc_profile_tc import ROOT, module
from validate_xa_maintenance_frames import maintenance

wire=module('xa_maintenance_actual_wire',ROOT/'tools/java-go-at-shared-lock/wire.py')
RESOURCE='jdbc:mysql://127.0.0.1:3306/admission'
HEX='dada010000003c00100201000000000d006f0000256a6462633a6d7973716c3a2f2f3132372e302e302e313a333330362f61646d697373696f6e0007'


def row(frame):
    return dict(frame_hex=frame.hex(),id=int.from_bytes(frame[12:16],'big',signed=True),kind=frame[9],payload_type=111,sha256=hashlib.sha256(frame).hexdigest(),connection=4,sequence=26,direction='tc-to-sdk')


def body(value):
    frame=bytearray(bytes.fromhex(HEX)[:16]+value);frame[3:7]=len(frame).to_bytes(4,'big');return row(frame)


class MaintenanceWire(unittest.TestCase):
    def test_actual_original_frame(self):
        value=wire.decode(row(bytes.fromhex(HEX)))
        self.assertEqual((value['branch_type'],value['resource'],value['save_days']),(0,RESOURCE,7))
        self.assertEqual(maintenance([dict(code=103,connection=4,sequence=1),value],RESOURCE),1)

    def test_signed_java_short_preserved(self):
        value=wire.decode(body(bytes.fromhex(HEX)[16:-2]+b'\xff\xff'))
        self.assertEqual(value['save_days'],-1)
        with self.assertRaises(ValueError):maintenance([dict(code=103,connection=4,sequence=1),value],RESOURCE)

    def test_invalid_branch(self):
        with self.assertRaises(RuntimeError):wire.decode(body(b'\x00o\xff'+bytes.fromhex(HEX)[19:]))

    def test_truncated_days(self):
        with self.assertRaises((RuntimeError,AssertionError)):wire.decode(body(bytes.fromhex(HEX)[16:-1]))

    def test_trailing_byte(self):
        with self.assertRaises((RuntimeError,AssertionError)):wire.decode(body(bytes.fromhex(HEX)[16:]+b'\x00'))

    def test_empty_resource(self):
        with self.assertRaises(RuntimeError):wire.decode(body(b'\x00o\x00\x00\x00\x00\x07'))

    def test_hash_mismatch(self):
        value=row(bytes.fromhex(HEX));value['sha256']='0'*64
        with self.assertRaises(RuntimeError):wire.decode(value)

    def test_unsupported_direction(self):self.reject_field('maintenance_direction','sdk-to-tc')
    def test_sync_cleanup(self):self.reject_field('kind',1)
    def test_wrong_resource(self):self.reject_field('resource',RESOURCE+'-other')
    def test_wrong_mode(self):self.reject_field('branch_type',3)
    def test_undocumented_retention(self):self.reject_field('save_days',8)

    def test_unregistered_connection(self):
        with self.assertRaises(ValueError):maintenance([wire.decode(row(bytes.fromhex(HEX)))],RESOURCE)

    def test_cleanup_before_registration(self):
        with self.assertRaises(ValueError):maintenance([dict(code=103,connection=4,sequence=30),wire.decode(row(bytes.fromhex(HEX)))],RESOURCE)

    def reject_field(self,key,value):
        parsed=wire.decode(row(bytes.fromhex(HEX)));parsed[key]=value
        with self.assertRaises(ValueError):maintenance([dict(code=103,connection=4,sequence=1),parsed],RESOURCE)


if __name__=='__main__':unittest.main()
