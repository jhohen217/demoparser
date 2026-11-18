import copy
import unittest
from .native_fixed_window_seam_v1 import select_window,calibrate,compare,METRICS,observed_label_rate


class FixedWindowSeamTests(unittest.TestCase):
    def setUp(self):
        self.rules=dict(weapon_class='CC4',gameplay_state=50,previous_gameplay_state=50,
            maximum_eye_angle_step_degrees=.02,maximum_duck_amount_change=.001,
            standing_duck_maximum=.01,crouched_duck_minimum=.99,root_step_bins=[.001],
            seek_warmup_labels=32,source_angle_jump_lookback_labels=16,movement_clock='source_packet_origins')
        self.window=dict(labels=[40,49],source_world_step_maximum=.001,minimum_pairs=8,minimum_fraction=.8)
        self.rows=[]
        for tick in range(39,50):
            self.rows.append(dict(demo_label=tick,active_weapon_wire_handle=42,pawn_model='pawn',weapon_model='c4',
                bone_order_sha256='rig',recorded_weapon_class='CC4',recorded_weapon_gameplay_state=50,
                source_motion=dict(m_angEyeAngles=[0,0,0],m_fFlags=1,m_flDuckAmount=0,m_iHealth=100),
                source_kinematics=dict(world_step_per_server_tick=0,planar_step_per_server_tick=0),
                label_boundary=dict(demo_label=tick,previous_demo_label=tick-1,label_delta=1,
                    previous_pawn_lifetime_and_model_match=True,world_root_step=.006,
                    **{k:.1 for k in METRICS})))
        self.envelope=dict(multiplier=1.05,position_epsilon=.0001,angle_epsilon_degrees=.001,minimum_pairs_per_group=8)

    def select(self,rows=None,window=None):
        return select_window(dict(rows=rows or self.rows),self.rules,window or self.window,1)

    def test_source_stationarity_keeps_native_root_motion_separate(self):
        window=self.select();self.assertTrue(window['coverage_passed']);self.assertEqual(window['eligible_pairs'],10)
        groups=calibrate(window,self.envelope);self.assertTrue(compare(window,groups)['passed'])

    def test_missing_candidate_label_cannot_pass_full_coverage(self):
        rows=[r for r in self.rows if r['demo_label']!=44]
        window=self.select(rows,dict(self.window,minimum_pairs=10,minimum_fraction=1))
        self.assertEqual(window['missing_labels'],[44]);self.assertFalse(window['coverage_passed'])
        self.assertFalse(compare(window,calibrate(self.select(),self.envelope))['passed'])

    def test_finger_outlier_fails_even_if_named_joints_match(self):
        window=self.select();groups=calibrate(window,self.envelope);bad=copy.deepcopy(window)
        bad['rows'][0]['metrics']['root_relative_max_bone_step']=1
        result=compare(bad,groups);self.assertFalse(result['passed'])
        self.assertEqual(result['rows'][0]['exceeded_metrics'],['root_relative_max_bone_step'])

    def test_warmup_overlap_and_incomplete_reference_refuse_calibration(self):
        with self.assertRaisesRegex(ValueError,'lead-in'):self.select(window=dict(self.window,labels=[20,29]))
        with self.assertRaisesRegex(ValueError,'coverage'):
            calibrate(self.select(window=dict(self.window,minimum_pairs=11)),self.envelope)

    def test_native_startup_spike_cannot_turn_into_a_permissive_envelope(self):
        rule=dict(self.envelope,maximum_genuine_metrics={k:1 for k in METRICS})
        window=self.select();window['rows'][0]['metrics']['root_relative_max_angle_degrees']=27
        with self.assertRaisesRegex(ValueError,'sanity ceilings'):calibrate(window,rule)

    def test_measured_playback_rate_uses_source_labels_and_wall_time(self):
        observation=dict(running_windows=[dict(rows=[dict(demo_label=100,elapsed_wall_seconds=.1),
            dict(demo_label=164,elapsed_wall_seconds=1.1)])])
        self.assertEqual(observed_label_rate(observation),64)


if __name__=='__main__':unittest.main()
