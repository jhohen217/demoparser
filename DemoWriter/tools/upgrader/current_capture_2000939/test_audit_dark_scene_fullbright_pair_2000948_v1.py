import unittest

import numpy as np

from .audit_dark_scene_fullbright_pair_2000948_v1 import measure_pair
from .audit_dark_scene_timing_lineage_2000948_v1 import measure_timing_lineage
from .owned_window_pixels_v1 import HEIGHT, WIDTH


class FullbrightPairTests(unittest.TestCase):
    def test_counts_only_stable_dark_pixels_in_both_render_modes(self):
        normal = np.full((HEIGHT, WIDTH, 3), 64, dtype=np.uint8)
        dark = normal.copy()
        dark[400, 200:206] = 4
        restored = dark.copy()
        restored[400, 200] = 64
        full = normal.copy()
        full[400, 202:204] = 4
        full_repeat = full.copy()
        full_repeat[400, 201] = 4

        data = measure_pair((dark, dark, restored, full, full_repeat), (normal,) * 5)

        self.assertEqual(data['dark_pixels'], 4)
        self.assertEqual(data['dark_pixels_equal_fullbright'], 2)
        self.assertEqual(data['dark_pixels_both_visible_fullbright'], 2)
        self.assertEqual(data['dark_pixels_converted_still_dark'], 2)

    def test_distinguishes_inherited_dark_pixels_from_timing_differences(self):
        genuine = np.full((HEIGHT, WIDTH, 3), 64, dtype=np.uint8)
        base = genuine.copy()
        base[400, 200:204] = 4
        timed = genuine.copy()
        timed[400, 202:206] = 4
        data = measure_timing_lineage((base,) * 5, (timed,) * 5, (genuine,) * 5)
        self.assertEqual(data['dark_base'], 4)
        self.assertEqual(data['dark_timed'], 4)
        self.assertEqual(data['dark_both'], 2)
        self.assertEqual(data['dark_base_only'], 2)
        self.assertEqual(data['dark_timed_only'], 2)
        self.assertEqual(data['dark_union_changed'], 4)
