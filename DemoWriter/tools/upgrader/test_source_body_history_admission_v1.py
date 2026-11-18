import unittest
import json
from .source_body_history_admission_v1 import HistoryAdmission,settling_updates
from .source_aim_overlay_values_v1 import AimOverlayValues
from .source_aim_values_v1 import f32
from .qualify_opening_body_history_v1 import first_known_change


class Contexts:
    def get(self,name,*,previous):
        if name=='ak':return dict(category=3,type=15)
        if name=='awp':return dict(category=3,type=13)
        if name=='knife':return dict(category=1,type=previous['type'])
        raise ValueError('unknown weapon')


class HistoryAdmissionTests(unittest.TestCase):
    def model(self):
        return HistoryAdmission(Contexts(),interval=1/64,settings=dict(hand_ik_seconds=.3,
            action_seconds=.4,transition_seconds=.3,recovery_out_seconds=.1))

    def step(self,b,tick,weapon='ak',**flags):
        return b.advance(tick,weapon=weapon,hand_enabled=flags.get('hand_enabled',True),
                         action_active=flags.get('action_active',False),action_ending=flags.get('action_ending',False))

    def test_knife_cannot_invent_an_inherited_subtype(self):
        b=self.model()
        for tick in range(1,201):self.step(b,tick,'knife')
        self.assertEqual(len(b.contexts),32);self.assertFalse(b.ready)
        self.assertNotIn('context',b.known_at)

    def test_long_idle_rifle_does_not_invent_recovery_state(self):
        b=self.model()
        for tick in range(1,201):self.step(b,tick)
        self.assertEqual(set(b.known_at),{'context','grip','hand','action'})
        self.assertFalse(b.ready)
        for tick in range(201,208):self.step(b,tick,'knife')
        self.assertTrue(b.ready);self.assertEqual(b.known_at['recovery'],207)

    def test_known_rifle_clears_unknown_knife_subtype_and_old_grip(self):
        b=self.model()
        for tick in range(1,101):self.step(b,tick,'knife')
        for tick in range(101,143):self.step(b,tick,'ak')
        self.assertTrue(b.ready)
        self.assertEqual(b.contexts,{(3,15)})
        self.assertGreaterEqual(b.known_at['grip'],100+b.required['grip'])

    def test_event_trigger_during_recovery_forgetting_refuses_that_witness(self):
        b=self.model()
        for tick in range(1,101):self.step(b,tick,'knife')
        self.step(b,101,'ak');self.step(b,102,'ak',action_ending=True)
        for tick in range(103,201):self.step(b,tick,'ak')
        self.assertFalse(b.ready);self.assertNotIn('recovery',b.known_at)

    def test_tick_gaps_and_oscillating_targets_do_not_count_as_elapsed_updates(self):
        b=self.model();self.step(b,1,'knife');self.step(b,500,'ak')
        self.assertFalse(b.ready)
        for tick in range(501,600):self.step(b,tick,'ak',hand_enabled=bool(tick%2))
        self.assertNotIn('hand',b.known_at)
        with self.assertRaises(ValueError):self.step(b,599)

    def test_required_counts_follow_native_float32_progress(self):
        self.assertEqual(settling_updates(.3,1/64),20)
        self.assertEqual(settling_updates(.4,1/64),26)
        self.assertEqual(settling_updates(.1,1/64),7)

    def test_certificate_agrees_with_adversarial_real_primitive_states(self):
        settings=dict(hand_ik_seconds=.3,action_seconds=.4,transition_seconds=.3,
                      recovery_in_seconds=.35,recovery_out_seconds=.1)
        states=[]
        for i in range(256):
            context=dict(category=i//32,type=i%32)
            overlay=AimOverlayValues(**settings,initial_context=context,initial_hand_enabled=False,
                                    initial_action_active=False,initial_recovery_active=False)
            overlay.grip.previous=dict(category=(i//32+3)%8,type=(i+11)%32)
            if i%2:overlay.recovery.set_duration(.1)
            for n,blend in enumerate((overlay.hand,overlay.action,overlay.recovery,overlay.grip.blend)):
                blend.mode=(i//(4**n))%4
                blend.elapsed=f32(blend.duration*(0,.25,.5,.999)[(i+n)%4])if blend.mode in (1,2)else 0.
            states.append([context,overlay])
        b=self.model()
        for tick in range(1,81):
            weapon='ak'if tick<=50 else'knife'if tick<=60 else'awp'
            self.step(b,tick,weapon)
            for state in states:
                state[0]=Contexts().get(weapon,previous=state[0])
                state[1].step(1/64,state[0],hand_enabled=True,action_active=False,action_ending=False)
            if b.ready:
                snapshots={json.dumps([state[0],state[1].snapshot()],sort_keys=True)for state in states}
                self.assertEqual(len(snapshots),1,tick)

    def test_post_death_gap_is_distinct_from_a_missing_living_phase(self):
        changes=[dict(tick=1,current_phase_available=False),dict(tick=4,current_phase_available=True),
                 dict(tick=101,current_phase_available=False)]
        self.assertEqual(first_known_change(dict(changes=changes),100),4)
        with self.assertRaises(ValueError):first_known_change(dict(changes=changes),102)


if __name__=='__main__':unittest.main()
