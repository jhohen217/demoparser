import unittest

import numpy as np

from .audit_dark_scene_layers_2000948_v1 import measure


class DarkSceneLayersTests(unittest.TestCase):
    def test_compares_only_paired_stable_scene_pixels(self):
        stock = np.full((180, 160, 3), 64, dtype=np.uint8)
        candidate = stock.copy()
        candidate[90, 70:75] = 4
        candidate[20, 70] = 4  # Excluded HUD band.
        restored = candidate.copy()
        restored[90, 70] = 64
        candidate_override = candidate.copy()
        candidate_override[90, 71:73] = 64
        candidate_repeat = candidate_override.copy()
        candidate_repeat[90, 71] = 4  # Unstable override sample.
        stock_override = stock.copy()
        stock_override[90, 73] = 4

        result = measure(
            (candidate, candidate, restored, {
                'paired': (candidate_override, candidate_repeat),
                'one_sided': (candidate_override, candidate_repeat),
            }),
            (stock, stock, stock, {'paired': (stock_override, stock_override)}),
        )

        self.assertEqual(result['dark_baseline'], 4)
        self.assertEqual(set(result['controls']), {'paired'})
        settled = result['controls']['paired']
        self.assertEqual(settled['dark_mask_stable'], 3)
        self.assertEqual(settled['candidate_becomes_visible'], 1)
        self.assertEqual(settled['stock_becomes_near_black'], 1)
        self.assertEqual(settled['pair_within_8'], 2)
