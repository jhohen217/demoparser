import copy
import unittest

from .audit_remaining_source_support_v1 import source_point,same_axes,signed_delta
from .prepare_body_catchup_source_pilot_v1 import cases
from .current_capture_2000939.planned_weapon_control_2000947_v14 import validate
from .audit_body_catchup_source_pilot_v1 import packet_pairs,summarize_window
from .prepare_view_stop_source_pilot_v1 import cases as view_stop_cases
from .audit_remaining_task_inputs_v1 import endpoint_labels
from .extend_source_control_tail_v1 import extend
from .prepare_repeated_view_input_pilot_v1 import repeated
from .forecast_view_hold_sample_support_v1 import conditional_pair


class SourceDriverTests(unittest.TestCase):
    def fixture(self,eye,scene):
        eligibility=dict(root_step_bins=[3.5,4.5],relative_aim_step_bins=[.1,.35,.7,1.4,2.8,5])
        before=dict(label=1,observed_time=1.,eye_sampled_source_angles=[0.,0.,0.],source_scene_sample=dict(angles=[0.,0.,0.],native_scene_angles_used_as_input=False),
                    source_sampled_relative_aim=dict(pitch=0.,yaw=0.),measured_bones_used_for_source_aim=False)
        after=copy.deepcopy(before);after.update(label=2,observed_time=1+1/64,eye_sampled_source_angles=[0.,eye,0.])
        after['source_scene_sample']['angles']=[0.,scene,0.];after['source_sampled_relative_aim']['yaw']=eye-scene
        annotation=dict(source_body_snapshot_label=2,source_motion=dict(m_angEyeAngles=[0,eye,0],m_angRotation=[0,scene,0]),
                        source_kinematics=dict(planar_step_per_server_tick=2.5,movement_relative_body_degrees=-150))
        ground=dict(context='landing_recovery',landing_age_server_ticks=2)
        return before,after,annotation,ground,ground,eligibility

    def test_equal_aim_rates_do_not_identify_the_input_driver(self):
        body_driven=source_point(*self.fixture(0,4));eye_driven=source_point(*self.fixture(4,0))
        self.assertAlmostEqual(body_driven['aim_rate'],eye_driven['aim_rate'])
        self.assertTrue(same_axes(body_driven,eye_driven,self.fixture(0,0)[-1]))
        self.assertEqual(body_driven['source_sampler_driver'],'eye_unchanged_scene_rotated')
        self.assertEqual(eye_driven['source_sampler_driver'],'eye_changed')

    def test_native_scene_angle_inputs_are_refused(self):
        args=list(self.fixture(0,4));args[1]['source_scene_sample']['native_scene_angles_used_as_input']=True
        with self.assertRaises(ValueError):source_point(*args)

    def test_wrapped_yaw_is_a_small_signed_change(self):
        self.assertEqual(signed_delta(179,-179),2)
        self.assertEqual(signed_delta(-179,179),-2)

    def test_all_declared_pilot_cases_use_the_existing_normal_input_bounds(self):
        plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',
                  weapon='ak47',expected_primary_item=7,view_input='ordinary_relative_yaw_axis',repeats=3,cases=cases())
        validate(plan);self.assertEqual(len(plan['cases']),4)
        self.assertTrue(all(case['warmup'][1]['commands']==['+jump']for case in plan['cases']))

    def packet_fixture(self):
        a=dict(tick=100,server_tick=1000,previous_packet_label=99,
               source_motion=dict(m_angEyeAngles=[4,179,0],m_angRotation=[0,179,0],m_fFlags=0),
               recorded_weapon=dict(class_name='CAK47',item=7,gameplay_state=11),
               source_kinematics=dict(elapsed_server_ticks=1,body_yaw_change_degrees=0,eye_yaw_change_degrees=0,
                                      eye_angle_max_step_per_server_tick=0,planar_step_per_server_tick=2,movement_relative_body_degrees=-135))
        b=copy.deepcopy(a);b.update(tick=102,server_tick=1002,previous_packet_label=100)
        b['source_motion']['m_angRotation'][1]=-177
        b['source_kinematics'].update(elapsed_server_ticks=2,body_yaw_change_degrees=4)
        return [a,b]

    def test_packet_rates_use_recorded_elapsed_ticks_and_wrap(self):
        rows=self.packet_fixture();result=packet_pairs(rows,2.8)[0]
        self.assertEqual(result['body_yaw_step_per_server_tick'],2)
        self.assertTrue(result['eye_held_exactly']);self.assertFalse(result['quiet_eye_fast_body'])
        rows[1]['server_tick']=1001;rows[1]['source_kinematics']['elapsed_server_ticks']=1
        self.assertTrue(packet_pairs(rows,2.8)[0]['quiet_eye_fast_body_ak_deploy'])

    def test_packet_clock_or_kinematic_inconsistency_is_refused(self):
        for field,value in [('previous_packet_label',99),('server_tick',1000)]:
            rows=self.packet_fixture();rows[1][field]=value
            with self.assertRaises(ValueError):packet_pairs(rows,2.8)
        rows=self.packet_fixture();rows[1]['source_kinematics']['body_yaw_change_degrees']=2
        with self.assertRaises(ValueError):packet_pairs(rows,2.8)

    def test_pitch_change_is_not_a_held_eye_and_idle_is_not_deploy(self):
        rows=self.packet_fixture();rows[1]['server_tick']=1001;rows[1]['source_kinematics']['elapsed_server_ticks']=1
        rows[1]['source_motion']['m_angEyeAngles'][0]=5
        self.assertFalse(packet_pairs(rows,2.8)[0]['quiet_eye_fast_body'])
        rows[1]['source_motion']['m_angEyeAngles'][0]=4;rows[1]['recorded_weapon']['gameplay_state']=50
        self.assertTrue(packet_pairs(rows,2.8)[0]['quiet_eye_fast_body'])
        self.assertFalse(packet_pairs(rows,2.8)[0]['quiet_eye_fast_body_ak_deploy'])

    def test_landing_comes_from_flags_not_a_command_timestamp(self):
        rows=self.packet_fixture();rows[0]['source_motion']['m_fFlags']=1
        c=copy.deepcopy(rows[1]);c.update(tick=103,server_tick=1003,previous_packet_label=102)
        c['source_kinematics'].update(elapsed_server_ticks=1,body_yaw_change_degrees=0)
        c['source_motion']['m_fFlags']=1;rows.append(c)
        result=summarize_window(dict(case='fixture',repeat=0,rows=rows),2.8)
        self.assertTrue(result['one_takeoff_and_landing'])
        self.assertEqual(result['transitions'][-1]['server_tick'],1003)
        self.assertEqual(result['near_landing'][-1]['landing_age_server_ticks'],0)

    def test_view_stop_cases_keep_mirrored_signs_and_the_three_landing_brackets(self):
        plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',
                  weapon='ak47',expected_primary_item=7,view_input='ordinary_relative_yaw_axis',repeats=3,cases=view_stop_cases())
        validate(plan);self.assertEqual(len(plan['cases']),6)
        for i,case in enumerate(plan['cases']):
            self.assertEqual(case['warmup'][-2]['commands'],['yaw 288 1 1']if i<3 else['yaw -288 1 1'])
            self.assertEqual(case['warmup'][-1]['at_seconds'],(.875,.90625,.9375)[i%3])
            self.assertEqual(case['warmup'][-1]['commands'],['yaw 0 1 1'])
            self.assertEqual(case['warmup'][0]['commands'],['slot3','+back'])

    def test_display_label_never_substitutes_for_sampled_recipe_clock(self):
        phase=dict(label=436,observed_time=2.,body_sampler=dict(endpoints=[127],requested_time=2.,effective_time=1.984375,delay_seconds=.015625),
                   source_scene_sample=dict(original_source_labels=[435]))
        self.assertEqual(endpoint_labels(phase,{127:435})['sampled_packet_labels'],[435])
        with self.assertRaises(ValueError):endpoint_labels(phase,{128:436})
        phase['body_sampler']['effective_time']=2.
        with self.assertRaises(ValueError):endpoint_labels(phase,{127:435})

    def test_tail_extension_preserves_all_commands_without_mutating_parent(self):
        plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',
                  weapon='ak47',expected_primary_item=7,view_input='ordinary_relative_yaw_axis',repeats=3,cases=view_stop_cases())
        original=copy.deepcopy(plan);changed=extend(plan)
        self.assertEqual(plan,original)
        for a,b in zip(plan['cases'],changed['cases']):
            self.assertEqual(b['duration_seconds']-a['duration_seconds'],.75)
            self.assertEqual({k:v for k,v in a.items()if k!='duration_seconds'},
                             {k:v for k,v in b.items()if k!='duration_seconds'})
        plan['cases'][0]['actions'].append(dict(at_seconds=.5,commands=['+back']))
        with self.assertRaises(ValueError):extend(plan)

    def test_repeated_inputs_are_explicit_bounded_and_end_with_the_declared_sign(self):
        plan=dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',
                  weapon='ak47',expected_primary_item=7,view_input='ordinary_relative_yaw_axis',repeats=3,cases=view_stop_cases())
        plan=extend(plan);original=copy.deepcopy(plan);changed=repeated(plan)
        self.assertEqual(plan,original)
        for i,case in enumerate(changed['cases']):
            pulses=case['warmup'][4:-1]
            self.assertEqual(len(pulses),(4,5,6)[i%3])
            self.assertEqual(pulses[-1]['commands'],['yaw 288 1 1']if i<3 else['yaw -288 1 1'])
            self.assertEqual([r['at_seconds']for r in pulses],[.75+j/32 for j in range(len(pulses))])
            self.assertEqual(case['warmup'][0]['commands'],['slot3','+back','+left'if i<3 else'+right'])

    def test_a_packet_eye_body_match_can_still_have_conditional_delayed_body_motion(self):
        rows=self.packet_fixture();a=rows[0];b=copy.deepcopy(a);c=copy.deepcopy(a)
        b.update(tick=101,server_tick=1001,previous_packet_label=100)
        c.update(tick=102,server_tick=1002,previous_packet_label=101)
        for r in (b,c):r['source_motion'].update(m_angEyeAngles=[4,-177,0],m_angRotation=[0,-177,0])
        value=conditional_pair(a,b,c)
        self.assertTrue(value['eye_held_exactly']);self.assertEqual(value['body_yaw_step_per_nominal_tick'],4)
        self.assertEqual(value['relative_yaw_before'],4);self.assertEqual(value['relative_yaw_after'],0)
        c['server_tick']=1003
        with self.assertRaises(ValueError):conditional_pair(a,b,c)


if __name__=='__main__':unittest.main()
