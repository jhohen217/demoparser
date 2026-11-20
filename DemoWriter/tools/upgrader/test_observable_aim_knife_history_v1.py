import unittest

from .source_aim_context_transition_v1 import AimContextTransition
from .source_aim_values_v1 import f32
from .source_body_history_admission_v1 import settling_updates


class KnifeSubtypeHistoryTests(unittest.TestCase):
    def test_settled_knife_grip_matches_its_own_unknown_subtype(self):
        interval = 1/64
        seconds = .3
        update_bound = 2*settling_updates(seconds, interval)+2
        for packed in range(256):
            initial = {'category': packed//32, 'type': packed%32}
            knife = {'category': 1, 'type': initial['type']}
            for previous in (initial, {'category': 3, 'type': (initial['type']+1)%32}):
                for mode in range(4):
                    for progress in (0., .5, .999):
                        grip = AimContextTransition(transition_seconds=seconds, initial_context=initial)
                        grip.previous = previous
                        grip.blend.mode = mode
                        if mode in (1, 2):
                            grip.blend.elapsed = f32(grip.duration*progress)
                        for _ in range(update_bound):
                            result = grip.step(interval, knife)
                        self.assertEqual(result, {'member90_raw8': 0, 'member95_raw3': 1,
                                                  'member96_raw5': knife['type']})
                        self.assertEqual(grip.previous, grip.current)


if __name__ == '__main__':
    unittest.main()
