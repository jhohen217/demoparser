import unittest

from .qangle_replay_policy_v3 import prediction
from .test_qangle_history_replay_v1 import K


class ConcreteQAnglePolicy(unittest.TestCase):
    def fixture(self):
        raw = bytearray(128)
        return dict(raw_network_hex=raw.hex(), requested_time=3., selected_angles=[0., 10., 0.], history=dict(
            edge_profile=dict(sha256='edge'), qangle_branch_profile=dict(sha256=
            'A50AB62694FC917FB8738C4B6CF93E54F1B03B477FD6A89F26F93183BCAFF626'),
            hermite_enabled_raw=1, extrapolation_enabled_raw=0, delay_bypassed=False,
            layout=dict(delay_seconds=1/64), entries=[dict(tick=128, seconds=2., angles=[0., 10., 0.]),
                                                   dict(tick=127, seconds=127/64, angles=[0., 0., 0.])]))

    def test_observed_disabled_extrapolation_holds_newest(self):
        result = prediction(self.fixture(), K)
        self.assertEqual(result['classification'], 'native_after_newest_hold')
        self.assertEqual(result['maximum_angle_error'], 0.)

    def test_enabled_extrapolation_is_not_silently_clamped(self):
        eye = self.fixture()
        eye['history']['extrapolation_enabled_raw'] = 1
        self.assertEqual(prediction(eye, K)['classification'], 'outside_history_branch_unmodelled')

    def test_three_point_selector_requires_concrete_type_proof(self):
        eye = self.fixture()
        del eye['history']['qangle_branch_profile']
        self.assertEqual(prediction(eye, K)['classification'], 'concrete_qangle_branch_not_bound')

    def test_bound_three_point_selector_uses_same_two_endpoints(self):
        eye = self.fixture()
        eye['requested_time'] = 129/64
        result = prediction(eye, K)
        self.assertEqual(result['classification'], 'native_delay_bracketed_blend')
        self.assertEqual(result['maximum_angle_error'], 0.)

    def test_special_rotation_remains_unmodelled(self):
        eye = self.fixture()
        raw = bytearray.fromhex(eye['raw_network_hex'])
        raw[0x40] = 1
        eye['raw_network_hex'] = raw.hex()
        self.assertEqual(prediction(eye, K)['classification'], 'special_rotation_branch_unmodelled')


if __name__ == '__main__':
    unittest.main()
