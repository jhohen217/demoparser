import copy
import unittest

from . import test_replay_scene_rotation_history_v1 as fixtures
from .replay_scene_rotation_history_v2 import replay
from .current_capture_2000939.readonly_combined_pose_phase_2000946_v6 import selector


class SceneResetReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SceneRotationReplayTests.setUpClass()
        cls.k = fixtures.SceneRotationReplayTests.k

    def fixture(self, tag=1):
        first = fixtures.SceneRotationReplayTests().scene()
        second = copy.deepcopy(first)
        first['mode'], second['mode'] = 0, 1
        raw = bytearray(80)
        raw[0x10], raw[0x12] = 0x20, 0xc8 | (tag & 7)
        return dict(header_hex=raw.hex(), selector_raw=raw[0x12], selector_signed=tag,
                    selector_from_original_paired_header=True,
                    reset_profile=dict(sha256='8DABB7E7154E65417F4CF866C872A724E41D8539B25F06E6011B0E133BE9F5F3'),
                    histories=[first, second])

    def test_selector_one_means_secondary_reset_not_third_ring(self):
        r = replay(self.fixture(), dict(phase=0, requested_time=0., delay_bypass_argument=0), self.k)
        self.assertEqual(r['source_context'], 1)
        self.assertEqual(r['endpoints'], [101])
        self.assertFalse(r['interpolator_cache_should_match'])
        self.assertFalse(r['reset_call_observed'])

    def test_minus_one_replays_primary_at_observed_time(self):
        r = replay(self.fixture(-1), dict(phase=0, requested_time=101.5/64, delay_bypass_argument=0), self.k)
        self.assertAlmostEqual(r['predicted_angles'][1], 45, places=5)
        self.assertTrue(r['interpolator_cache_should_match'])

    def test_ambiguous_zero_selector_is_not_fitted_to_an_endpoint(self):
        r = replay(self.fixture(0), dict(phase=0, requested_time=101.5/64, delay_bypass_argument=0), self.k)
        self.assertEqual(r['classification'], 'scene_selector_ambiguous_or_unmodelled')

    def test_missing_allocated_context_is_refused(self):
        s = self.fixture()
        s['histories'].pop()
        with self.assertRaisesRegex(ValueError, 'Every actual'):
            replay(s, {}, self.k)

    def test_forged_decoded_selector_is_refused(self):
        s = self.fixture()
        s['selector_signed'] = -1
        with self.assertRaisesRegex(ValueError, 'Original paired'):
            replay(s, {}, self.k)

    def test_exact_signed_bits_do_not_use_phase_plus_one(self):
        self.assertEqual(selector(0xc9), 1)
        self.assertEqual(selector(0xcf), -1)


if __name__ == '__main__':
    unittest.main()
