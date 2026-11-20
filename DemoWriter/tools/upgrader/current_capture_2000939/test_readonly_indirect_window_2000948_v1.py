"""Check stable foreground selection for the in-memory lighting probe."""

import unittest

import numpy as np

from .readonly_indirect_window_2000948_v1 import measure_indirect


class IndirectWindow(unittest.TestCase):
    def test_separates_the_restored_layer_from_background_changes(self):
        background = np.full((160, 160, 3), 100, np.uint8)
        dark_background = background - 10
        on = background.copy()
        on[80, 80:82] = 70
        stable_repeat = on.copy()
        stable_repeat[80, 81] = 99
        dark_on = dark_background.copy()
        dark_on[80, 80:82] = 35
        result = measure_indirect((on, background, stable_repeat),
                                  (dark_on, dark_background, dark_on), (on, background, on))
        self.assertEqual(result['stable_viewmodel']['pixels'], 1)
        self.assertEqual(result['stable_viewmodel']['changed'], 1)
        self.assertEqual(result['stable_viewmodel']['mean_signed_rgb'], [35, 35, 35])
        self.assertEqual(result['stable_background']['mean_signed_rgb'], [10, 10, 10])

    def test_background_lighting_alone_creates_no_viewmodel(self):
        image = np.full((160, 160, 3), 100, np.uint8)
        dark = image - 20
        result = measure_indirect((image, image, image), (dark, dark, dark), (image, image, image))
        self.assertEqual(result['stable_viewmodel'], {'pixels': 0})
        self.assertGreater(result['stable_background']['changed'], 0)


if __name__ == '__main__':
    unittest.main()
