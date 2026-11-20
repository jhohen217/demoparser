import unittest
from fractions import Fraction

from .braking_blend_response_v1 import TOPOLOGY, masses, quantize, stock_profile


class BrakingBlendResponseTests(unittest.TestCase):
    def test_training_aligns_after_the_partial_x_cut_and_unwraps_phase(self):
        layouts = (
            ('run_s', 'walk_s', 'run_sw'),
            ('walk_sw', 'walk_s', 'run_sw'),
            ('walk_sw', 'run_sw', 'walk_s'),
            ('run_sw', 'walk_sw', 'walk_s'),
            ('idle', 'walk_sw', 'walk_s'),
            ('walk_sw', 'idle', 'walk_s'),
        )
        phases = (63870, 65180, 824, 1925, 2961, 3985)
        velocities = (185, 15, 0, 0, 0, 0)
        weights = ((164, 185), (211, 126), (132, 131), (230, 145), (201, 152), (119, 154))
        response = [
            dict(offset=index - 1, label=1800 + index, velocity_xy=[velocity, 43],
                 recipe=dict(topology=TOPOLOGY.hex(),
                             samplers=[dict(resource=clip + '_rifle.vnmclip_c', phase=phase) for clip in clips],
                             blends=dict(zip(('task2.blend.weight_raw8', 'task4.blend.weight_raw8'), pair))))
            for index, (clips, phase, velocity, pair) in enumerate(zip(layouts, phases, velocities, weights, strict=True))
        ]
        profile = stock_profile(dict(response=response))
        self.assertEqual([stride for _, stride in profile], [1180, 1101, 1036, 1024])
        self.assertEqual(profile[0][0], masses((132, 131)))
        outgoing, idle, common = masses((119, 154))
        self.assertEqual(profile[3][0], (idle, outgoing, common))

    def test_intermediate_shared_walk_clears_the_direction_before_switching(self):
        midpoint = (Fraction(48, 100), Fraction(0), Fraction(52, 100))
        inner, outer = quantize(midpoint)
        self.assertEqual(inner, 0)
        self.assertEqual(masses((inner, outer))[1], 0)


if __name__ == '__main__':
    unittest.main()
