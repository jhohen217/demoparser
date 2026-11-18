import unittest

from .native_qangle_blend_2000946_v1 import blend
from .audit_qangle_history_v1 import prediction

K = {'0x1740177': 3.5564498901367188, '0x1740189': .5, '0x17401a7': 1.435189962387085,
     '0x17401af': .21563799679279327, '0x17401c2': 1.0602099895477295,
     '0x17401d6': 3.2451999187469482, '0x17401de': .8480129837989807,
     '0x17401ea': 1.090399980545044, '0x17401fd': 1.}


class HistoryReplay(unittest.TestCase):
    def fixture(self):
        return dict(requested_time=129/64, selected_angles=[0., 90., 0.], history=dict(
            delay_bypassed=False, layout=dict(delay_seconds=1/64), entries=[
                dict(tick=128, seconds=2., angles=[0., 90., 0.]),
                dict(tick=127, seconds=127/64, angles=[0., 0., 0.])]))

    def test_angular_wrap_takes_short_rotation(self):
        value = blend([0., 179., 0.], [0., -179., 0.], .5, K)
        self.assertLess(abs(abs(value[1])-180.), 1e-4)

    def test_endpoints_preserve_wire_values(self):
        old, new = [0., 180., 0.], [0., -179., 0.]
        self.assertEqual(blend(old, new, 0, K), old)
        self.assertEqual(blend(old, new, 1, K), new)

    def test_delay_comes_from_observed_argument_and_context(self):
        eye = self.fixture()
        result = prediction(eye, K)
        self.assertEqual(result['effective_time'], 2.)
        self.assertEqual(result['fraction'], 1.)
        eye['history']['delay_bypassed'] = True
        self.assertEqual(prediction(eye, K)['classification'], 'outside_bracketed_history')

    def test_missing_bypass_is_not_inferred_from_a_good_match(self):
        eye = self.fixture()
        del eye['history']['delay_bypassed']
        self.assertEqual(prediction(eye, K)['classification'], 'delay_bypass_not_observed')

    def test_outside_history_is_retained_without_extrapolation_guess(self):
        eye = self.fixture()
        eye['requested_time'] += 1.
        result = prediction(eye, K)
        self.assertEqual(result['classification'], 'outside_bracketed_history')
        self.assertNotIn('predicted_angles', result)
        self.assertTrue(result['cached_equals_newest'])


if __name__ == '__main__':
    unittest.main()
