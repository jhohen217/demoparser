import unittest

from .source_sampled_validation_plan_v1 import validate_focus, validate_window_labels


class FullValidationScopeTests(unittest.TestCase):
    def test_independent_keeps_all207_pairs(self):
        starts = [100+i*50 for i in range(9)]
        spans = [[s+5,s+27] for s in starts]
        validate_focus('independent-control', starts, spans, [])
        spans[-1][-1] -= 1
        with self.assertRaisesRegex(ValueError, '207-pair'):
            validate_focus('independent-control', starts, spans, [])

    def test_candidate_cannot_drop_a_known_failed_pair(self):
        validate_focus('candidate', [428], [[437,455]], [[448,449],[449,450],[450,451]])
        with self.assertRaisesRegex(ValueError, 'full19-pair'):
            validate_focus('candidate', [428], [[448,455]], [[448,449],[449,450],[450,451]])

    def test_many_samples_do_not_hide_a_missing_label(self):
        native = dict(running_windows=[dict(requested_tick=100, rows=[dict(demo_label=t)
            for t in range(100,132) for _ in range(8) if t != 115])])
        with self.assertRaisesRegex(ValueError, 'All32'):
            validate_window_labels(native)


if __name__ == '__main__':
    unittest.main()
