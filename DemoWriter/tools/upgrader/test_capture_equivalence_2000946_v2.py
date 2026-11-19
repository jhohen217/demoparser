import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from . import capture_equivalence_2000946_v2 as capture


class CurrentCollectorControls(unittest.TestCase):
    def fixture(self):
        root = Path(capture.__file__).parent/'current_capture_2000939'
        wrapper = capture.io.pin(root/'capture_readonly_pose_2000946_v33.py')
        n = dict(reader=wrapper, producer=capture.io.pin(root/'capture_readonly_pose_step_2000946_v4.py'),
            adapter_sources=[wrapper, capture.io.pin(root/'readonly_combined_pose_phase_2000946_v6.py')],
            exact_seek=True, label_boundaries=True, fast_mode=True, observer_preroll_ticks=2,
            seek_timescale=.125, fps_limit=30, run_sample_limit=1500,
            demo_prediction_control=dict(actual=0), demo_prediction_control_restored=True,
            running_windows=[dict(timescale=.125, wall_seconds=4)])
        return n, [wrapper]

    def test_current_collector_is_accepted(self):
        n, wrappers = self.fixture()
        capture.check_capture(n, wrappers)

    def test_old_or_changed_collector_is_not_normalized(self):
        n, wrappers = self.fixture()
        n['reader'] = dict(path='old-reader')
        with self.assertRaisesRegex(ValueError, 'Exact current'):
            capture.check_capture(n, wrappers)

    def test_budget_fps_prediction_and_window_changes_are_refused(self):
        n, wrappers = self.fixture()
        for key, value in [('fps_limit', 60), ('run_sample_limit', 6000), ('observer_preroll_ticks', 3)]:
            changed = dict(n, **{key: value})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'Unchanged preroll'):
                capture.check_capture(changed, wrappers)
        changed = copy.deepcopy(n)
        changed['running_windows'][0]['wall_seconds'] = 8
        with self.assertRaises(ValueError):
            capture.check_capture(changed, wrappers)


if __name__ == '__main__':
    unittest.main()
