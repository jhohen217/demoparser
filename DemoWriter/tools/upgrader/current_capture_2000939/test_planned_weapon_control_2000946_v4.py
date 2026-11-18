import math
import unittest

from .planned_weapon_control_2000946_v4 import scheduled_view


class ContinuousControlViewTests(unittest.TestCase):
    def test_phase_boundary_does_not_introduce_a_camera_jump(self):
        for amplitude in (1.25, 2.5, 5, 10):
            spec = dict(pitch=-1.2, yaw=185, yaw_amplitude=amplitude,
                        pitch_amplitude=.5, frequency_hz=2)
            epsilon = 1e-6
            before = scheduled_view(spec, .8-epsilon, 0)
            after = scheduled_view(spec, epsilon, .8)
            for actual, limit in zip((abs(a-b) for a, b in zip(after, before)),
                                     (.5*2*math.pi*2, amplitude*2*math.pi*2)):
                self.assertLessEqual(actual, 2*epsilon*limit+1e-10)


if __name__ == '__main__':
    unittest.main()
