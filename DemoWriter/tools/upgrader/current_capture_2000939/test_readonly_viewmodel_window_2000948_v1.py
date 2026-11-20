import unittest

import numpy as np

from .readonly_viewmodel_window_2000948_v1 import measure


class ViewmodelWindowTest(unittest.TestCase):
    def test_only_reproducible_toggle_difference_is_counted(self):
        on = np.full((4, 5, 3), 60, dtype=np.uint8)
        off = on.copy()
        restored = on.copy()
        off[2:4, 2:4] = 160
        off[0, 0] = restored[0, 0] = 100
        off[1, 1] = 64

        self.assertEqual(measure(on, off, restored), dict(
            repeat_changed_gt8=1, toggle_changed_gt8=4, enabled_max_channel=60,
            disabled_max_channel=160, bounds=[2, 2, 4, 4],
            enabled_mean_rgb=[60.0, 60.0, 60.0], enabled_near_black_fraction=0.0))

    def test_missing_toggle_difference_has_no_inferred_bounds_or_brightness(self):
        frame = np.full((3, 3, 3), 120, dtype=np.uint8)
        result = measure(frame, frame, frame)
        self.assertEqual(result['toggle_changed_gt8'], 0)
        self.assertIsNone(result['bounds'])
        self.assertIsNone(result['enabled_mean_rgb'])
