from math import sqrt
import unittest

from .audit_native_attachment_phases_v1 import attachment_error, phase_samples


class NativeAttachmentPhaseTests(unittest.TestCase):
    def test_preview_and_confirmed_draw_have_distinct_ages(self):
        samples = [
            dict(frame=20, label=98, held=10, item=59),
            dict(frame=21, label=99, held=20, item=7, state=11, clock_time=1 - 1 / 256, stamp=1),
            dict(frame=22, label=100, held=20, item=7, state=11, clock_time=1, stamp=1),
            dict(frame=23, label=109, held=10, item=59, state=11, clock_time=2, stamp=2),
        ]
        phases, switches = phase_samples(samples, 100, 10, 20)
        self.assertEqual(switches, [-1, 9])
        self.assertIs(phases['rifle_draw', -1], samples[1])
        self.assertIs(phases['rifle_draw', 0], samples[2])
        self.assertIs(phases['knife_return', 0], samples[3])
        samples[1]['clock_time'] = 1
        with self.assertRaisesRegex(ValueError, 'Duplicate draw phase'):
            phase_samples(samples, 100, 10, 20)

    def test_offsets_remove_pawn_translation_and_rotation(self):
        candidate = dict(pawn_root=[0, 0, 0], pawn_quaternion=[0, 0, 0, 1],
                         anchor=[1, 0, 0], weapon_root=[3, 0, 0])
        stock = dict(pawn_root=[5, 5, 0], pawn_quaternion=[0, 0, sqrt(.5), sqrt(.5)],
                     anchor=[5, 5, 0], weapon_root=[5, 8, 0])
        error = attachment_error(candidate, stock)
        self.assertAlmostEqual(error['anchor_error'], 1)
        self.assertAlmostEqual(error['weapon_root_error'], 0)
        self.assertAlmostEqual(error['attachment_vector_error'], 1)


if __name__ == '__main__':
    unittest.main()
