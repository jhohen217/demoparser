import copy
import struct
import unittest

from .audit_scene_rotation_history_v1 import reparse
from .current_capture_2000939.readonly_combined_pose_phase_2000946_v4 import entries
from .current_capture_2000939.readonly_qangle_history_2000946_v1 import layout


class ColdSceneHistoryTests(unittest.TestCase):
    def fixture(self):
        header = bytearray(32)
        struct.pack_into('<QI', header, 0, 0x10000, (1 << 6) | (2 << 13) | (2 << 19))
        struct.pack_into('<f', header, 24, 1/64)
        raw = bytearray(208)
        struct.pack_into('<ihH', raw, 0, 101, 1, 3)
        struct.pack_into('<ihH', raw, 8, 100, 0, 5)
        raw[16:112] = bytes([71])*96
        raw[112:208] = bytes([82])*96
        return dict(context_header_hex=header.hex(),
                    layout=dict(layout(header), bytes=208, value_stride=96), entries=entries(header, raw))

    def test_original_active_storage_reconstructs(self):
        reparse(self.fixture())

    def test_forged_decoded_tick_is_refused(self):
        value = self.fixture()
        value['entries'][0]['tick'] += 1
        with self.assertRaisesRegex(ValueError, 'reparse exactly'):
            reparse(value)

    def test_reused_value_slot_requires_identical_bytes(self):
        value = self.fixture()
        value['entries'][1]['value_slot'] = value['entries'][0]['value_slot']
        with self.assertRaisesRegex(ValueError, 'consistent active'):
            reparse(value)

    def test_inconsistent_capacity_byte_count_is_refused(self):
        value = self.fixture()
        value['layout']['bytes'] -= 1
        with self.assertRaisesRegex(ValueError, 'layout required'):
            reparse(value)


if __name__ == '__main__':
    unittest.main()
