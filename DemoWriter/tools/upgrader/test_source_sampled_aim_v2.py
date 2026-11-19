import json
from pathlib import Path
import unittest

from .source_sampled_aim_v2 import scene_angles


class SourceSceneConditioningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.constants = json.loads((Path(__file__).parent/'profiles/qangle_history_2000946_v4.json').read_text(encoding='utf8'))['blend_constants']

    def test_interpolation_reads_only_original_source_values(self):
        value = scene_angles(dict(classification='native_scene_rotation_blend', endpoints=[100, 101],
            alpha=.5, branch='primary_interpolation', predicted_angles=[0, 170, 0]),
            {'100': 50, '101': 51}, {'50': [0, 0, 0], '51': [0, 90, 0]}, self.constants)
        self.assertAlmostEqual(value['angles'][1], 45, places=5)
        self.assertFalse(value['native_scene_angles_used_as_input'])
        self.assertEqual(value['original_source_labels'], [50, 51])

    def test_reset_uses_exact_recorded_secondary_snapshot_tick(self):
        value = scene_angles(dict(classification='native_secondary_newest_reset_candidate', endpoints=[101],
            branch='secondary_newest_reset', predicted_angles=[0, 0, 0]),
            {'101': 51}, {'51': [0, 60, 0]}, self.constants)
        self.assertEqual(value['angles'], [0, 60, 0])

    def test_missing_original_source_point_is_not_filled_from_native(self):
        with self.assertRaises(KeyError):
            scene_angles(dict(classification='exact_scene_rotation_endpoint', endpoints=[101],
                branch='primary_interpolation', predicted_angles=[0, 90, 0]), {}, {}, self.constants)

    def test_unknown_selector_is_not_silently_sampled(self):
        with self.assertRaisesRegex(ValueError, 'Supported original-source'):
            scene_angles(dict(classification='scene_selector_ambiguous_or_unmodelled'), {}, {}, self.constants)


if __name__ == '__main__':
    unittest.main()
