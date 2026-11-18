import copy
import unittest
from .planned_weapon_control_2000946_v1 import validate,view_at,MODELS
from .audit_planned_control_timeline_2000946_v1 import observed_transitions


def plan():
    return dict(schema='planned-genuine-weapon-control.2000946.v1',team=3,agent_model=MODELS[3],weapon='ak47',
        expected_primary_item=7,repeats=3,cases=[dict(name='stationary_switch',position=[-1947,-965,-400],
        view=dict(pitch=0,yaw=185,yaw_amplitude=0,pitch_amplitude=0,frequency_hz=1),settle_seconds=1.,
        warmup_seconds=.5,warmup=[dict(at_seconds=0,commands=['slot1'])],duration_seconds=1.,
        actions=[dict(at_seconds=0,commands=['slot3']),dict(at_seconds=.2,commands=['slot1'])])])


class PlannedWeaponControlTests(unittest.TestCase):
    def test_model_commands_and_timing_are_bounded_before_launch(self):
        self.assertEqual(validate(plan()),plan())
        for field,value in [('commands',['quit']),('commands',['slot1; quit']),('at_seconds',-1),('at_seconds',float('nan'))]:
            bad=plan();bad['cases'][0]['actions'][0][field]=value
            with self.assertRaises(ValueError):validate(bad)
        for key,value in [('team',1),('agent_model',MODELS[2]),('weapon','ak47;quit'),('repeats',2)]:
            bad=plan();bad[key]=value
            with self.assertRaises(ValueError):validate(bad)
        bad=plan();bad['cases'][0]['actions'][1]['at_seconds']=0
        with self.assertRaises(ValueError):validate(bad)

    def test_view_schedule_is_prescribed_and_never_fits_observed_motion(self):
        view=dict(pitch=1,yaw=185,yaw_amplitude=2,pitch_amplitude=.5,frequency_hz=1)
        original=copy.deepcopy(view)
        self.assertEqual(view_at(view,0),(1,185))
        self.assertEqual(view_at(view,.25),(1.5,187))
        self.assertEqual(view,original)

    def test_actual_short_switch_and_state_change_survive_request_timing(self):
        rows=[dict(tick=t,server_tick=t+100,active_wire_handle=h,item=item,gameplay_state=state)
              for t,h,item,state in [(1,10,42,11),(2,20,7,11),(3,10,42,11),(4,10,42,50),(5,10,42,50)]]
        transitions=observed_transitions(rows)
        self.assertEqual([r['tick']for r in transitions],[1,2,3,4])
        self.assertEqual([r['opening_observation']for r in transitions],[True,False,False,False])


if __name__=='__main__':unittest.main()
