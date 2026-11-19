import copy
import unittest

from .source_graph_aim_inputs_2000947_v1 import FIELDS, recorded_inputs


class RecordedAimInputsTests(unittest.TestCase):
    def rows(self):
        return [dict(tick=10, entity_id=421, class_id=45, serial=693,
                     field_path=[i], field_name=name, schema_type=schema,
                     value={'QAngle': 'VecXYZ([0.0, 0.0, 0.0])',
                            'float32': 'F32(0.0)', 'GameTick_t': 'I32(0)'}[schema])
                for i, (name, schema) in enumerate(FIELDS.values())]

    def read(self, rows):
        return recorded_inputs(rows, entity_id=421, class_id=45, serial=693, labels=[10])

    def test_baseline_zero_is_present_not_missing(self):
        value = self.read(self.rows())[0]
        self.assertEqual(value['fields']['predictable_velocity']['value'], [0., 0., 0.])
        self.assertEqual(value['fields']['predictable_fraction']['value'], 0.)
        self.assertFalse(value['evaluated_punch_at_animation_time_qualified'])

    def test_missing_never_defaults_to_zero(self):
        rows = self.rows()
        rows.pop(5)
        with self.assertRaisesRegex(ValueError, 'unknown is not zero'):
            self.read(rows)

    def test_other_lifetime_or_clock_is_refused(self):
        for key, value in [('serial', 694), ('entity_id', 422), ('class_id', 46), ('tick', 11)]:
            rows = self.rows()
            rows[0][key] = value
            with self.assertRaises(ValueError):
                self.read(rows)

    def test_types_nonfinite_bad_vector_and_fraction_refused(self):
        for index, key, value in [(0, 'schema_type', 'Vector'),
                                   (0, 'value', 'VecXYZ([NaN, 0, 0])'),
                                   (0, 'value', 'VecXYZ([0, 0])'),
                                   (0, 'value', 'VecXYZ([true, 0, 0])'),
                                   (2, 'value', 'I32(2147483648)'),
                                   (3, 'value', 'F32(1.0)'),
                                   (3, 'value', 'F32(nan)'),
                                   (3, 'value', 'U32(0)')]:
            with self.subTest(value=value):
                rows = self.rows()
                rows[index][key] = value
                with self.assertRaises(ValueError):
                    self.read(rows)

    def test_duplicate_paths_and_names_are_refused(self):
        rows = self.rows()
        rows.append(copy.deepcopy(rows[0]))
        with self.assertRaises(ValueError):
            self.read(rows)
        rows[-1]['field_path'] = [99]
        with self.assertRaises(ValueError):
            self.read(rows)

    def test_paths_must_stay_bound_across_labels(self):
        rows = self.rows()
        extra = copy.deepcopy(rows)
        for row in extra:
            row['tick'] = 11
        extra[0]['field_path'] = [99]
        with self.assertRaises(ValueError):
            recorded_inputs(rows+extra, entity_id=421, class_id=45, serial=693, labels=[10, 11])


if __name__ == '__main__':
    unittest.main()
