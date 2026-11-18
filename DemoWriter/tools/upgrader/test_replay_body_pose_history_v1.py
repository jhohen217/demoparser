import unittest

from .current_capture_2000939.readonly_body_pose_history_2000946_v4 import phase
from .replay_body_pose_history_v1 import replay, transform


class NativeTransformBlend(unittest.TestCase):
    def test_antipodal_quaternions_take_short_path(self):
        a = (0.,0.,0.,1.,0.,0.,0.,1.)
        b = (10.,0.,0.,1.,0.,0.,0.,-1.)
        self.assertEqual(transform(a,b,.5), (5.,0.,0.,1.,0.,0.,0.,1.))

    def test_endpoint_does_not_renormalize_or_change_sign(self):
        a = (0.,0.,0.,1.,0.,0.,0.,.9999999)
        b = (10.,0.,0.,1.,0.,0.,0.,-1.)
        self.assertEqual(transform(a,b,0), a)
        self.assertEqual(transform(a,b,1), b)

    def test_native_signed_selector_maps_to_stored_argument_slot(self):
        self.assertEqual(phase(199), 0)
        self.assertEqual(phase(192), 1)
        with self.assertRaises(ValueError):
            phase(193)

    def test_missing_argument_cannot_be_replaced_by_neighbor_tick(self):
        self.assertEqual(replay({}), dict(classification='native_call_arguments_not_observed'))


if __name__ == '__main__':
    unittest.main()
