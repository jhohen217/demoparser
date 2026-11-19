import copy
import json
from pathlib import Path
import unittest
from .test_live_server_recoil_values_2000947_v1 import sample
from .live_server_recoil_values_2000947_v2 import evaluate

class PriorInputs(unittest.TestCase):
    def test_native_firing_transition_regression_witnesses(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/live_server_recoil_2000947_v2.json').read_bytes())
        self.assertEqual(len(fixture['rows']),12)
        for row in fixture['rows']:
            result=evaluate(row['current'],row['previous'])
            for axis in('pitch','yaw'):
                self.assertLessEqual(abs(result[axis]-row['observed'][axis]),.002,row['case'])
            self.assertGreater(row['same_snapshot_error'],.002)
    def rows(self):
        row=sample();row.update(global_tick_candidate=100,pawn_full_handle=42,controller_full_handle=7,pawn=4096,controller=8192)
        previous=copy.deepcopy(row);previous['global_tick_candidate']=99
        return row,previous
    def test_prior_bases_and_current_clock_are_separate(self):
        row,previous=self.rows();row['server_recoil']['predictable']['angle']=[30.,0.,0.]
        got=evaluate(row,previous)
        self.assertEqual(got['evaluation_time'],dict(tick=91,fraction=.25));self.assertEqual(got['pitch'],5.)
        self.assertTrue(got['current_base_differs']);self.assertEqual(got['base_input_global_tick'],99)
        self.assertEqual(row['server_recoil']['predictable']['angle'],[30.,0.,0.])
    def test_missing_same_or_skipped_tick_is_refused(self):
        row,previous=self.rows()
        for wrong in [None,dict(previous,global_tick_candidate=100),dict(previous,global_tick_candidate=98)]:
            with self.assertRaises(ValueError):evaluate(row,wrong)
    def test_generation_and_damage_transitions_are_refused(self):
        row,previous=self.rows();previous['pawn_full_handle']=43
        with self.assertRaises(ValueError):evaluate(row,previous)
        row,previous=self.rows();previous['server_recoil']['damage_bypass_raw']=1
        with self.assertRaises(ValueError):evaluate(row,previous)

if __name__=='__main__':unittest.main()
