import unittest

from .audit_qangle_history_v4 import select_history_clock
from .verify_qangle_replay_validation_v1 import require_window_coverage


class SourceHistoryCoverage(unittest.TestCase):
    def test_retained_old_tick_selected_without_offset(self):
        clock = {2692: 2506, 2741: 2555, 2742: 2556}
        self.assertEqual(select_history_clock(clock, [2555], {2692}),
                         {2692: 2506, 2741: 2555})

    def test_absent_tick_is_not_synthesized(self):
        self.assertEqual(select_history_clock({2741: 2555}, [], {2692}), {})

    def test_every_selected_case_once(self):
        require_window_coverage([1084, 1378, 1673], [1673, 1084, 1378])

    def test_missing_case_refused(self):
        with self.assertRaises(ValueError):
            require_window_coverage([1084, 1378, 1673], [1084, 1378])

    def test_duplicate_case_refused(self):
        with self.assertRaises(ValueError):
            require_window_coverage([1084, 1378], [1084, 1378, 1378])


if __name__ == '__main__':
    unittest.main()
