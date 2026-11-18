import hashlib
import struct
import unittest

from .audit_body_pose_history_v1 import verify_snapshot


class SnapshotEvidence(unittest.TestCase):
    def fixture(self):
        value = struct.pack('<QQ', 0x1800, 0x2000)+bytes(48)
        raw = struct.pack('<8f', 0.,0.,0.,1.,0.,0.,0.,1.)
        snapshot = dict(value_hex=value.hex(), available=True, resource=0x1800, data=0x2000,
                        transforms_hex=raw.hex(), transform_sha256=hashlib.sha256(raw).hexdigest().upper())
        return snapshot, value, raw

    def test_retained_finite_snapshot_is_recomputed(self):
        snapshot, value, raw = self.fixture()
        self.assertEqual(verify_snapshot(snapshot, value, 1), raw)

    def test_single_bit_corruption_refused(self):
        snapshot, value, raw = self.fixture()
        snapshot['transforms_hex'] = (b'\x01'+raw[1:]).hex()
        with self.assertRaises(ValueError):
            verify_snapshot(snapshot, value, 1)

    def test_another_buffer_address_refused(self):
        snapshot, value, _ = self.fixture()
        snapshot['data'] = 0x3000
        with self.assertRaises(ValueError):
            verify_snapshot(snapshot, value, 1)

    def test_partial_pose_refused(self):
        snapshot, value, _ = self.fixture()
        with self.assertRaises(ValueError):
            verify_snapshot(snapshot, value, 2)


if __name__ == '__main__':
    unittest.main()
