import copy
import unittest

from .checkpoint_field_observations_v1 import reconcile


class CheckpointFieldObservationTests(unittest.TestCase):
    def row(self):
        return dict(tick=3841, entity_id=421, serial=280, class_id=45,
                    field_path=[87, 1], field_name='m_hActiveWeapon',
                    schema_type='CHandle<CBasePlayerWeapon>', value='U32(10027487)')

    def test_identical_checkpoint_observations_retain_evidence(self):
        row = self.row()
        unique, evidence = reconcile([row, copy.deepcopy(row)], {3841})
        self.assertEqual(unique, [row])
        self.assertEqual(evidence, [dict(field=row, observations=2)])
        self.assertEqual(len([row, row]), len(unique) + sum(x['observations']-1 for x in evidence))

    def test_noncheckpoint_duplicates_and_conflicts_fail(self):
        row = self.row()
        with self.assertRaisesRegex(ValueError, 'outside'):
            reconcile([row, copy.deepcopy(row)], set())
        for field, value in [('value', 'U32(1)'), ('schema_type', 'uint32'),
                             ('field_name', 'another_field')]:
            altered = dict(row, **{field: value})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'Conflicting'):
                reconcile([row, altered], {3841})

    def test_generations_remain_distinct(self):
        row = self.row()
        rows = [row, dict(row, serial=281)]
        unique, evidence = reconcile(rows, {3841})
        self.assertEqual(unique, rows)
        self.assertEqual(evidence, [])


if __name__ == '__main__':
    unittest.main()
