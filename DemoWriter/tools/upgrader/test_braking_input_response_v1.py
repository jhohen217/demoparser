import copy
import re
import unittest

from .audit_braking_input_response_v1 import packet_response
from .prepare_braking_input_sweep_v1 import sweep


class PacketResponseTests(unittest.TestCase):
    def pair(self,eye=(0.,0.,0.),body=(0.,0.,0.),ticks=1):
        a=dict(tick=10,server_tick=100,previous_packet_label=9,
            source_motion=dict(m_angEyeAngles=[0.,0.,0.],m_angRotation=[0.,0.,0.]))
        b=dict(tick=11,server_tick=100+ticks,previous_packet_label=10,
            source_motion=dict(m_angEyeAngles=list(eye),m_angRotation=list(body)))
        return a,b

    def test_common_view_rotation_cancels_and_uses_no_native_phase(self):
        a,b=self.pair(eye=(0,40,0),body=(0,40,0));saved=copy.deepcopy((a,b))
        result=packet_response(a,b,1/64)
        self.assertEqual(result['relative_ray_step_per_source_tick'],0.)
        self.assertFalse(result['actual_native_sampler_phase_used']);self.assertEqual((a,b),saved)

    def test_rate_uses_actual_server_interval_including_sparse_packets(self):
        a,b=self.pair(eye=(0,.44,0),ticks=2);result=packet_response(a,b,1/64)
        self.assertAlmostEqual(result['relative_ray_step_per_source_tick'],.22,places=5)
        self.assertEqual(result['elapsed_seconds'],2/64)

    def test_wrapped_common_turn_does_not_create_a_full_rotation(self):
        a,b=self.pair(eye=(0,-179.1,0),body=(0,-180,0))
        a['source_motion'].update(m_angEyeAngles=[0,179.9,0],m_angRotation=[0,179,0])
        self.assertAlmostEqual(packet_response(a,b,1/64)['relative_ray_step_per_source_tick'],0.,places=6)

    def test_inconsistent_clock_and_previous_publication_refuse(self):
        a,b=self.pair(ticks=0)
        with self.assertRaises(ValueError):packet_response(a,b,1/64)
        a,b=self.pair();b['previous_packet_label']=8
        with self.assertRaises(ValueError):packet_response(a,b,1/64)


class SweepTests(unittest.TestCase):
    def fixture(self):
        cases=[]
        for sign in('positive','negative'):
            cases.append(dict(name=sign+'_counter_lateral',position=[1900,-2200,-400],
                view=dict(pitch=4.3825,yaw=40,yaw_amplitude=0,pitch_amplitude=0,frequency_hz=2),
                settle_seconds=2.,warmup_seconds=1.1,duration_seconds=1.5,
                warmup=[dict(at_seconds=0,commands=['slot3','+back']),dict(at_seconds=.5,commands=['slot1']),
                    dict(at_seconds=.75,commands=['yaw 320 1 1'])],
                actions=[dict(at_seconds=0,commands=['yaw -320 1 1']),dict(at_seconds=.125,commands=['-back','+forward']),
                    dict(at_seconds=.15625,commands=['-forward','+left']),dict(at_seconds=.21875,commands=['-left','yaw 0 1 1'])]))
        return dict(schema='planned-genuine-weapon-control.2000947.v1',team=2,agent_model='agents/models/tm_phoenix/tm_phoenix.vmdl',
            weapon='ak47',expected_primary_item=7,repeats=3,view_input='ordinary_relative_yaw_axis',cases=cases)

    def test_sweep_preserves_physical_input_schedule_and_original_plan(self):
        plan=self.fixture();saved=copy.deepcopy(plan);result=sweep(plan,[64,80,96])
        self.assertEqual(plan,saved);self.assertEqual(len(result['cases']),6)
        for i,case in enumerate(result['cases']):
            base=plan['cases'][i//3];amplitude=[64,80,96][i%3]
            for key in('position','view','warmup_seconds','duration_seconds'):self.assertEqual(case[key],base[key])
            for phase in('warmup','actions'):
                for before,after in zip(base[phase],case[phase],strict=True):
                    self.assertEqual(before['at_seconds'],after['at_seconds'])
                    self.assertEqual([c for c in before['commands']if not c.startswith('yaw ')],[c for c in after['commands']if not c.startswith('yaw ')])
                    for command in after['commands']:
                        if match:=re.fullmatch(r'yaw (-?\d+) 1 1',command):self.assertIn(abs(int(match[1])),(0,amplitude))

    def test_duplicate_or_unbounded_amplitudes_refuse(self):
        for values in([64,64,80],[64,80,321],[64.,80,96]):
            with self.assertRaises(ValueError):sweep(self.fixture(),values)


if __name__=='__main__':unittest.main()
