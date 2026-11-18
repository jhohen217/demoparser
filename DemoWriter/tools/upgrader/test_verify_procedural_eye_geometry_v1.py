import struct
import unittest

from .verify_procedural_eye_geometry_v1 import verify_row


class RawEyeVerification(unittest.TestCase):
    def fixture(self):
        raw = bytearray(128)
        raw[0x70] = 1
        struct.pack_into('<2f', raw, 0x30, 1., 1.)
        profile = dict(network_bytes=128, flags_in_network=0x48, sampling_enabled_in_network=0x70,
                       cached_angles_in_network=[0x18, 0x24], cached_times_in_network=0x30, radius=1000.)
        eye = dict(raw_network_hex=raw.hex(), selector=-1, slot=0, flags=0, sample_mode=0,
                   sample_times_raw_hex=struct.pack('<2f', 1., 1.).hex(), requested_time=1.,
                   selected_angles=[0., 0., 0.], direct_network_angles=[0., 0., 0.],
                   selected_cache_time_matches_requested=True, parent_position=[0., 0., 0.],
                   target_position=[1000., 0., 0.], geometry=dict(actual_parent_to_target=[1000., 0., 0.],
                   expected_world_target=[1000., 0., 0.], actual_radius=1000., position_error=0.))
        row = dict(procedural_input=eye, source_comparison=dict(native_direct_angles=[0., 0., 0.],
                   source_angles=[0., 0., 0.], f32_bit_exact=True))
        return row, profile

    def test_exact_raw_cache_is_recomputed(self):
        row, profile = self.fixture()
        self.assertTrue(verify_row(row, profile, -1.)['cache_time_matches'])

    def test_changed_angle_bytes_or_timestamp_are_refused(self):
        for offset in (0x18, 0x30):
            row, profile = self.fixture()
            raw = bytearray.fromhex(row['procedural_input']['raw_network_hex'])
            struct.pack_into('<f', raw, offset, 2.)
            row['procedural_input']['raw_network_hex'] = raw.hex()
            with self.assertRaises(ValueError):
                verify_row(row, profile, -1.)

    def test_false_source_match_is_refused(self):
        row, profile = self.fixture()
        row['source_comparison']['source_angles'][1] = 10.
        with self.assertRaises(ValueError):
            verify_row(row, profile, -1.)


if __name__ == '__main__':
    unittest.main()
