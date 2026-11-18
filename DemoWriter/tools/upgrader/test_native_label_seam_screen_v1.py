import copy
import unittest
from .native_label_seam_screen_v1 import wrapped_step,context,calibrate,classify,boundary_rows,same_capture,focus_gate,validate_reference


class NativeLabelSeamScreenTests(unittest.TestCase):
    def test_source_aim_step_changes_reference_group_without_changing_pose_metrics(self):
        rules=dict(self.rules,eye_step_bins=[.1,.35,.7,1.4,2.8])
        row=copy.deepcopy(self.row);row['source_kinematics']=dict(eye_angle_max_step_per_server_tick=.25)
        first,reason=context(row,row,rules);self.assertIsNone(reason);self.assertTrue(first.endswith('|eye_step:1'))
        row['source_kinematics']['eye_angle_max_step_per_server_tick']=.9
        second,reason=context(row,row,rules);self.assertIsNone(reason);self.assertTrue(second.endswith('|eye_step:3'))
        self.assertNotEqual(first,second)
        row['source_kinematics']={}
        self.assertEqual(context(row,row,rules)[1],'missing_source_eye_step')

    def test_derived_reference_cannot_masquerade_as_untouched_genuine(self):
        observation=dict(schema='owned-readonly-derived-control-playback.2000946.v1')
        with self.assertRaisesRegex(ValueError,'untouched genuine'):
            validate_reference({},None,dict(source='original',candidate='derived'),observation)
        with self.assertRaisesRegex(ValueError,'Explicit qualified'):
            validate_reference(dict(reference_kind='unreviewed'),None,{},observation)

    def test_derived_classification_still_requires_every_focused_pair(self):
        capture=dict(focus_labels=[634,635],minimum_focus_pairs=2,required_focus_pairs=[[634,635]],
            within_reference_classification='within_reference_envelope')
        rows=[dict(demo_label=t,previous_demo_label=t-1,group='g',classification='within_reference_envelope')
            for t in (634,635)]
        self.assertTrue(focus_gate(rows,capture)['passed'])
        rows[-1]['classification']='outside_reference_envelope'
        self.assertFalse(focus_gate(rows,capture)['passed'])
        with self.assertRaises(ValueError):focus_gate(rows,dict(capture,within_reference_classification='outside_reference_envelope'))

    def setUp(self):
        self.rules=dict(weapon_class='CAK47',gameplay_state=50,previous_gameplay_state=50,
            maximum_eye_angle_step_degrees=5,maximum_duck_amount_change=.05,
            standing_duck_maximum=.05,crouched_duck_minimum=.95,root_step_bins=[.5,1.5,3,4.5],
            seek_warmup_labels=8,source_angle_jump_lookback_labels=16)
        self.row=dict(active_weapon_wire_handle=123,pawn_model='pawn',weapon_model='AK',bone_order_sha256='a',
            recorded_weapon_class='CAK47',recorded_weapon_gameplay_state=50,demo_label=10,
            source_motion=dict(m_angEyeAngles=[0,179,0],m_fFlags=1,m_flDuckAmount=0,m_iHealth=100),
            label_boundary=dict(label_delta=1,previous_pawn_lifetime_and_model_match=True,
                previous_demo_label=9,demo_label=10,world_root_step=2,
                root_relative_max_joint_step=3,root_relative_max_joint_angle_degrees=10))

    def test_angle_wrap_does_not_create_a_false_discontinuity(self):
        previous=copy.deepcopy(self.row);previous['source_motion']['m_angEyeAngles'][1]=-179
        self.assertEqual(wrapped_step(179,-179),2)
        self.assertIsNone(context(self.row,previous,self.rules)[1])

    def test_health_actions_weapon_changes_and_skipped_labels_remain_exclusions(self):
        for key,value,reason in [('active_weapon_wire_handle',456,'weapon_switch'),
                                 ('recorded_weapon_gameplay_state',100,'action_or_action_transition')]:
            altered=copy.deepcopy(self.row);altered[key]=value
            self.assertEqual(context(altered,self.row,self.rules)[1],reason)
        altered=copy.deepcopy(self.row);altered['label_boundary']['label_delta']=2
        self.assertEqual(context(altered,self.row,self.rules)[1],'skipped_labels')

    def test_sparse_reference_is_uncovered_and_an_outlier_is_not_a_pose_failure_claim(self):
        rule=dict(minimum_pairs_per_group=12,position_floor_units=.01,angle_floor_degrees=.05,limit_factor=1.5)
        row=dict(group='g',exclusion=None,metrics=self.row['label_boundary'])
        self.assertEqual(classify(row,calibrate([row]*11,rule)),'uncovered_reference_group')
        groups=calibrate([row]*12,rule)
        self.assertEqual(classify(row,groups),'within_genuine_reference_envelope')
        large=copy.deepcopy(row);large['metrics']['root_relative_max_joint_step']=5
        self.assertEqual(classify(large,groups),'outside_genuine_reference_envelope')

    def test_settling_and_after_turn_context_are_explicit(self):
        rows=[]
        for label in range(9,31):
            row=copy.deepcopy(self.row);row['demo_label']=label
            row['label_boundary'].update(previous_demo_label=label-1,demo_label=label)
            row['source_motion']['m_angEyeAngles'][1]=0 if label<12 else 90
            rows.append(row)
        result=boundary_rows(dict(rows=rows),self.rules,[9])
        self.assertEqual(result[1]['exclusion'],'post_seek_settling')
        self.assertEqual(next(r for r in result if r['demo_label']==20)['exclusion'],'recent_eye_angle_jump')
        self.assertIsNone(result[-1]['exclusion'])

    def test_explicit_transition_plan_separates_draw_and_duck_contexts(self):
        rules=dict(self.rules,state_pairs=[[11,11],[11,50],[50,50]],include_stance_transitions=True,duck_direction_epsilon=.001)
        previous=copy.deepcopy(self.row);row=copy.deepcopy(self.row)
        previous['recorded_weapon_gameplay_state']=row['recorded_weapon_gameplay_state']=11
        row['source_motion']['m_flDuckAmount']=.1
        key,reason=context(row,previous,rules)
        self.assertIsNone(reason);self.assertIn('|crouch_enter|',key);self.assertTrue(key.endswith('|state:11>11'))
        self.assertEqual(context(row,previous,self.rules)[1],'action_or_action_transition')
        row['recorded_weapon_gameplay_state']=50
        self.assertTrue(context(row,previous,rules)[0].endswith('|state:11>50'))

    def test_interpolated_bone_step_does_not_replace_recorded_source_speed(self):
        rules=dict(self.rules,movement_clock='source_packet_origins')
        self.assertEqual(context(self.row,self.row,rules)[1],'missing_source_kinematics')
        row=copy.deepcopy(self.row);row['source_kinematics']=dict(planar_step_per_server_tick=3.36)
        key,reason=context(row,row,rules)
        self.assertIsNone(reason);self.assertTrue(key.endswith('|3'))
        row['label_boundary']['world_root_step']=.2
        self.assertEqual(context(row,row,rules)[0],key)

    def test_reference_pool_rejects_camera_or_reader_changes(self):
        baseline=dict(producer='capture',reader='reader',runtime='runtime',running_metrics='metrics',
                      requested_observer_modes=[3],fast_mode=True)
        same_capture(baseline,baseline)
        with self.assertRaisesRegex(ValueError,'observation budget'):
            same_capture(baseline,dict(baseline,run_sample_limit=2500))
        for key,value in [('requested_observer_modes',[2]),('fast_mode',False),('reader','different')]:
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError,'Same capture'):same_capture(baseline,dict(baseline,**{key:value}))
        with self.assertRaisesRegex(ValueError,'Same observer preroll'):
            same_capture(baseline,dict(baseline,observer_preroll_ticks=8))
        with self.assertRaisesRegex(ValueError,'Same fixed frame-time'):
            same_capture(baseline,dict(baseline,fixed_frame_time=1/64))
        with self.assertRaisesRegex(ValueError,'Same observation-control producers'):
            same_capture(baseline,dict(baseline,observer_preroll_source='different'))

    def test_repeated_packet_snapshot_does_not_hide_a_recorded_crouch_transition(self):
        row=copy.deepcopy(self.row);row['source_motion']['m_flDuckAmount']=.57
        row['source_kinematics']=dict(duck_amount_change=.08)
        rules=dict(self.rules,include_stance_transitions=True,duck_direction_epsilon=.001,
                   stance_clock='source_packet_origins')
        key,reason=context(row,row,rules)
        self.assertIsNone(reason);self.assertIn('|crouch_enter|',key)
        row['source_kinematics']=None
        self.assertEqual(context(row,row,rules)[1],'missing_source_stance_delta')

    def test_all_bone_outlier_cannot_hide_behind_small_named_joint_error(self):
        rule=dict(minimum_pairs_per_group=12,position_floor_units=.01,angle_floor_degrees=.05,limit_factor=1.1,
                  metric_limits={'root_relative_max_joint_step':dict(factor=1.1,absolute_allowance=.001),
                                 'root_relative_max_angle_degrees':dict(factor=1.1,absolute_allowance=.01)})
        metrics=dict(self.row['label_boundary'],root_relative_max_angle_degrees=20)
        row=dict(group='g',exclusion=None,metrics=metrics)
        groups=calibrate([row]*12,rule)
        self.assertEqual(classify(row,groups),'within_genuine_reference_envelope')
        outlier=copy.deepcopy(row);outlier['metrics']['root_relative_max_angle_degrees']=23
        self.assertEqual(classify(outlier,groups),'outside_genuine_reference_envelope')
        self.assertAlmostEqual(groups['g']['metric_limits']['root_relative_max_angle_degrees']['limit'],22.01)

    def test_required_entry_pair_cannot_be_replaced_by_many_other_passes(self):
        capture=dict(focus_labels=[625,656],minimum_focus_pairs=30,required_focus_pairs=[[634,635]])
        rows=[dict(demo_label=t,previous_demo_label=t-1,group='g',
                   classification='within_genuine_reference_envelope')for t in range(625,657)]
        self.assertTrue(focus_gate(rows,capture)['passed'])
        rows[10]['classification']='uncovered_reference_group'
        gate=focus_gate(rows,capture)
        self.assertFalse(gate['passed']);self.assertEqual(gate['required_pairs_missing'],[])
        self.assertEqual(gate['required_pairs_not_passed'],[[634,635]])
        rows.pop(10)
        self.assertEqual(focus_gate(rows,capture)['required_pairs_missing'],[[634,635]])


if __name__=='__main__':unittest.main()
