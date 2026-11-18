import unittest

from .audit_procedural_eye_geometry_v1 import compare_angles, boundary_diagnostics


class ProceduralEyeAudit(unittest.TestCase):
    def test_wrap_equivalence_does_not_hide_distinct_wire_values(self):
        result = compare_angles([0., 180., 0.], [0., -180., 0.])
        self.assertFalse(result['f32_bit_exact'])
        self.assertEqual(result['wrapped_difference'], [0., 0., 0.])

    def test_float32_source_identity_is_distinct_from_text_precision(self):
        result = compare_angles([1., 2., 3.], [1.+1e-9, 2., 3.])
        self.assertTrue(result['f32_bit_exact'])

    def test_boundaries_use_first_observations_and_preserve_label_gaps(self):
        def row(label, value):
            eye = dict(predicted_root_relative_target=[value, 0, 0], observed_root_relative_target=[value+.001, 0, 0])
            return dict(demo_label=label, graph_fields=dict(_observed_runtime_tasks=dict(procedural_eye=eye)))
        result = boundary_diagnostics(dict(rows=[row(100, 0), row(100, 10), row(102, 3)]))
        self.assertEqual(len(result), 1)
        self.assertEqual((result[0]['previous_demo_label'], result[0]['demo_label']), (100, 102))
        self.assertEqual(result[0]['predicted_helper_step'], 3)


if __name__ == '__main__':
    unittest.main()
