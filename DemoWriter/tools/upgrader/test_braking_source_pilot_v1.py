import copy
import unittest

from .audit_braking_source_pilot_v1 import summarize


class BrakingPacketTests(unittest.TestCase):
    def fixture(self):
        rows=[]
        for i in range(32):
            speed=max(0.,3.-max(0,i-13)*.25)
            rows.append(dict(tick=100+i,server_tick=1000+2*i,previous_packet_label=99+i if i else None,
                source_motion=dict(m_angEyeAngles=[0.,0.,0.],m_angRotation=[0.,0.,0.],m_fFlags=0 if 2<=i<7 else 1),
                source_kinematics=dict(elapsed_server_ticks=2,eye_yaw_change_degrees=0.,body_yaw_change_degrees=0.,
                    eye_angle_max_step_per_server_tick=0.,planar_step_per_server_tick=speed,movement_relative_body_degrees=-180.),
                recorded_weapon=dict(class_name='CAK47',item=7,gameplay_state=11)))
        return dict(case='coast',repeat=0,rows=rows)

    def test_braking_age_uses_recorded_server_clock_and_keeps_complete_trace(self):
        window=self.fixture();saved=copy.deepcopy(window);result=summarize(window)
        self.assertEqual(window,saved);self.assertTrue(result['one_takeoff_and_landing'])
        trace=result['near_brake_packet_trace']
        self.assertEqual([r['landing_age_server_ticks']for r in trace],list(range(12,41,2)))
        self.assertEqual(trace[0]['pair'],[112,113]);self.assertEqual(trace[0]['server_pair'],[1024,1026])
        self.assertEqual(result['maximum_planar_deceleration'],.25)
        self.assertTrue(result['packet_trace_is_not_native_sampled_motion'])

    def test_inconsistent_source_clock_or_kinematics_refuses(self):
        window=self.fixture();window['rows'][15]['previous_packet_label']=0
        with self.assertRaises(ValueError):summarize(window)
        window=self.fixture();window['rows'][15]['source_kinematics']['elapsed_server_ticks']=1
        with self.assertRaises(ValueError):summarize(window)

    def test_missing_landing_cannot_supply_braking_context(self):
        window=self.fixture()
        for row in window['rows'][7:]:row['source_motion']['m_fFlags']=0
        result=summarize(window);self.assertFalse(result['one_takeoff_and_landing'])
        self.assertEqual(result['near_brake_packet_trace'],[]);self.assertIsNone(result['maximum_planar_deceleration'])


if __name__=='__main__':unittest.main()
