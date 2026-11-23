"""Check that offset history starts at exact zero on both held generations."""

import unittest

from .initialize_airborne_root_history_v1 import add_zero_publications


class InitializeAirborneRootHistory(unittest.TestCase):
    def setUp(self):
        self.case = dict(crouch=20, pawn=dict(entity=7, class_id=38, serial=12),
                         held=dict(entity=9, class_id=102, serial=21))
        self.writes = [
            dict(tick=20, entity_index=subject['entity'], class_id=subject['class_id'],
                 serial=subject['serial'], field_path=[9, 18],
                 value=dict(type='quantizedf32', value=dict(value=-7.59, max_abs_error=.025)))
            for subject in (self.case['pawn'], self.case['held'])
        ]

    def test_initializes_both_lifetimes_without_changing_the_onset(self):
        seeded = add_zero_publications(self.writes, [self.case])
        self.assertEqual(seeded[2:], self.writes)
        self.assertEqual([(row['tick'], row['entity_index'], row['serial']) for row in seeded[:2]],
                         [(16, 7, 12), (16, 9, 21)])
        for write in seeded[:2]:
            self.assertEqual(write['value']['value'], {'value': 0., 'max_abs_error': 0.})

    def test_refuses_to_replace_an_existing_publication(self):
        prior = [dict(self.writes[0], tick=16)]
        with self.assertRaisesRegex(ValueError, 'overlaps an existing publication'):
            add_zero_publications(self.writes, [self.case], prior)

    def test_requires_the_exact_held_generation(self):
        other_weapon = dict(self.case['held'], serial=22)
        with self.assertRaisesRegex(ValueError, 'One onset write required'):
            add_zero_publications(self.writes, [dict(self.case, held=other_weapon)])
