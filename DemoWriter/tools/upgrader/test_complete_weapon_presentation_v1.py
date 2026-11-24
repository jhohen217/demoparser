import unittest

from .complete_weapon_presentation_v1 import plant_evidence


class PlantEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.target = {'sha256': 'target'}
        self.client = {'sha256': 'client'}
        self.plants = [(dict(start=488), 13, dict(label=500, pawn_wire=7, c4=11, server_tick=5500,
                                                   deadline=86.0))]
        self.rows = [
            dict(label=label, frame=frame, client_tick=5000+label, held=11 if label < 500 else 13,
                 pawn_predictable=1, weapon_predictable=1, deadline=86.0, anchor_distance=.05)
            for frame, label in enumerate(489+phase//4 for phase in range(68))
        ]
        self.report = dict(
            demo=self.target, modules={'client.dll': self.client}, state='observations_collected', failures=[],
            demo_prediction_control={'actual': 1}, demo_prediction_control_restored=True,
            frame_time_controls_restored=True, owned_process_closed=True, process_exit_code=0,
            source_unchanged=True, runtime_unchanged=True, alias_removed=True, adapter_sources_unchanged=True,
            dll_injection=False, frames_saved=0, process_memory_writes=0, engine_function_calls=0,
            continuous_opening={'windows': [dict(start=488, edge=500, pawn=7, outgoing=11, incoming=13,
                                                 rows=self.rows)]},
        )

    def score(self):
        return plant_evidence(self.plants, self.report, self.target, self.client)

    def test_binds_all_frames_to_the_original_switch_and_deadline(self):
        result, = self.score()
        self.assertEqual((result['label'], result['client_tick'], result['predicted_phases']), (500, 5500, 68))

    def test_active_prediction_is_required_for_every_phase(self):
        self.rows[0]['weapon_predictable'] = 0
        with self.assertRaisesRegex(ValueError, 'Complete predicted'):
            self.score()

    def test_wrong_clock_is_rejected_at_the_correct_label(self):
        first = next(row for row in self.rows if row['label'] == 500)
        first['client_tick'] += 1
        with self.assertRaisesRegex(ValueError, 'return clock differs'):
            self.score()

    def test_candidate_and_client_must_match_capture(self):
        self.report['demo'] = dict(sha256='different')
        with self.assertRaisesRegex(ValueError, 'exact final demo and current client'):
            self.score()


if __name__ == '__main__':
    unittest.main()
