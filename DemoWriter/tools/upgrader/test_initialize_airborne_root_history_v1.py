"""Check that offset history starts at exact zero on both held generations."""

import unittest

from .initialize_airborne_root_history_v1 import add_zero_publications, interrupted_release_writes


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


class InterruptedAirborneRelease(unittest.TestCase):
    def setUp(self):
        self.pawn = dict(entity=7, class_id=38, serial=12)
        self.held = dict(entity=9, class_id=102, serial=21)
        active = self.held['entity'] | (self.held['serial'] << 14)
        curve = [-7.59375, -6.1875, -4.78125, -3.375, 4.21875, 2.8125, 1.40625, 0.]
        self.rows = [
            dict(label=20+age, offset=age, active=active, flags=0, resident_root=0.,
                 duck=float(0 <= age < 4), movement_root=curve[age] if 0 <= age < len(curve) else 0.)
            for age in range(-4, 9)
        ]
        self.clock = dict(crouch=20, body=self.pawn, held=self.held, states=self.rows)

    def test_pulses_the_held_generation_at_both_recorded_stance_edges(self):
        writes = interrupted_release_writes(self.clock, [9, 11], [9, 18])
        self.assertEqual(len(writes), 14)
        weapon = [(r['tick'], r['value']['value']['value']) for r in writes if r['entity_index'] == self.held['entity']]
        self.assertEqual(weapon, [(16, 0.), (20, -7.59375), (21, 0.), (24, 7.59375), (25, 0.)])
        pawn = [r for r in writes if r['entity_index'] == self.pawn['entity']]
        self.assertEqual([r['tick'] for r in pawn], [16, *range(20, 28)])
        self.assertEqual([r['value']['value']['value'] for r in pawn[1:]],
                         [r['movement_root'] for r in self.rows[4:-1]])

    def test_requires_source_release_at_the_sign_change(self):
        self.rows[8]['duck'] = 1.
        with self.assertRaisesRegex(ValueError, 'airborne stance edges'):
            interrupted_release_writes(self.clock, [9, 11], [9, 18])

    def test_rejects_a_switch_to_another_generation(self):
        self.rows[8]['active'] += 1 << 14
        with self.assertRaisesRegex(ValueError, 'one held generation'):
            interrupted_release_writes(self.clock, [9, 11], [9, 18])
