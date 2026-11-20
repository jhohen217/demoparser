import unittest

import numpy as np

from .audit_dark_scene_lighting_2000948_v1 import dark_pixel_response
from .audit_dark_scene_render_controls_2000948_v1 import measure_variants
from .owned_window_pixels_v1 import HEIGHT, WIDTH


class DarkPixelResponseTests(unittest.TestCase):
    def test_separates_indirect_response_from_agreeing_bright_controls(self):
        original = np.full((HEIGHT, WIDTH, 3), 64, dtype=np.uint8)
        candidate = original.copy()
        candidate[400:405, 200:210] = 4
        genuine_off = original.copy()
        genuine_off[400:405, 200:205] = 4
        trial = (candidate, candidate, candidate, candidate, candidate)
        genuine = (original, original, genuine_off, genuine_off, original)
        data = dark_pixel_response(trial, genuine, genuine)
        self.assertEqual(data['dark_against_agreeing_controls'],
                         {'pixels': 50, 'box_xyxy': [200, 400, 210, 405]})
        self.assertEqual(data['candidate_matches_both_controls_without_indirect'], 25)
        self.assertEqual(data['both_controls_below_visible_without_indirect'], 25)
        self.assertEqual(data['either_control_changes_with_indirect'], 25)
        self.assertEqual(data['candidate_stays_near_black'], 50)

    def test_excludes_unstable_pixels_and_disagreement_between_control_ticks(self):
        original = np.full((HEIGHT, WIDTH, 3), 64, dtype=np.uint8)
        candidate = original.copy()
        candidate[400, 200:205] = 4
        candidate_repeat = candidate.copy()
        candidate_repeat[400, 200] = 64
        other = original.copy()
        other[400, 201] = 4
        other[400, 202] = 128
        data = dark_pixel_response(
            (candidate, candidate_repeat, candidate, candidate, candidate),
            (original,) * 5,
            (other,) * 5,
        )
        self.assertEqual(data['primary_dark']['pixels'], 4)
        self.assertEqual(data['dark_against_both']['pixels'], 3)
        self.assertEqual(data['dark_against_agreeing_controls']['pixels'], 2)

    def test_render_override_measurement_requires_baseline_restoration(self):
        original = np.full((HEIGHT, WIDTH, 3), 64, dtype=np.uint8)
        candidate = original.copy()
        candidate[400, 200:204] = 4
        restored = candidate.copy()
        restored[400, 200] = 64
        variant = candidate.copy()
        variant[400, 201:203] = 64
        variant_repeat = variant.copy()
        variant_repeat[400, 201] = 4
        data = measure_variants(
            (candidate, candidate), restored, {'override': (variant, variant_repeat)}, (original,) * 5,
        )
        self.assertEqual(data['dark_pixels'], 3)
        response = data['variants']['override']
        self.assertEqual(response['dark_pixels_stable'], 2)
        self.assertEqual(response['dark_pixels_still_near_black'], 1)
        self.assertEqual(response['dark_pixels_matching_genuine'], 1)
