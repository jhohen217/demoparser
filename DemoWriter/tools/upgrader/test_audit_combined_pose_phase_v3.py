import struct
import unittest

from .audit_combined_pose_phase_v3 import require_direct_source_eye


class DirectSourceEyeControls(unittest.TestCase):
    def test_original_float32_source_representation_is_preserved(self):
        native = list(struct.unpack('<3f', struct.pack('<3f', 0., 165.27316, 0.)))
        require_direct_source_eye(native, [0., 165.27316, 0.])

    def test_one_changed_native_bit_is_not_hidden_by_cache_agreement(self):
        raw = bytearray(struct.pack('<3f', 0., 165.27316, 0.))
        raw[4] ^= 1
        changed = struct.unpack('<3f', raw)
        with self.assertRaisesRegex(ValueError, 'Exact original-source direct'):
            require_direct_source_eye(changed, [0., 165.27316, 0.])


if __name__ == '__main__':
    unittest.main()
