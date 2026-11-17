import unittest
from unittest.mock import patch

from .aim_lifecycle_control_2000943_v1 import cvar_value,snapshot,PHASES


class Observer:
    def __init__(self):self.drift=False;self.locals=0
    def clock(self):return dict(tick_candidate=500,time_candidate=7.8125)
    def local_player(self):
        self.locals+=1
        return dict(pawn_index=421,pawn_wire_handle=10001 if self.drift and self.locals>1 else 10000)
    def bound_actor(self,index,wire):return dict(index=index,source_wire_handle=wire,active_weapon_full_handle=20000)
    def animation_state(self,actor):return dict(pawn=dict(m_nServerGraphInstanceIteration=1))


class LifecycleTests(unittest.TestCase):
    def test_numeric_cvar_readback_is_exact_and_unique(self):
        self.assertEqual(cvar_value('mp_respawnwavetime_ct = 0\n','mp_respawnwavetime_ct'),0)
        self.assertEqual(cvar_value('mp_respawn_on_death_ct = false\n','mp_respawn_on_death_ct'),0)
        self.assertEqual(cvar_value('mp_respawn_on_death_ct = true\n','mp_respawn_on_death_ct'),1)
        for text in('Unknown command','mp_respawnwavetime_ct = nan','mp_respawnwavetime_ct = 0\nmp_respawnwavetime_ct = 1'):
            with self.assertRaises(ValueError):cvar_value(text,'mp_respawnwavetime_ct')

    def test_local_generation_drift_is_not_accepted_as_a_respawn_sample(self):
        m=Observer()
        with patch('tools.upgrader.current_capture_2000939.aim_lifecycle_control_2000943_v1.weapon_identity',
                   return_value=dict(weapon_full_handle=20000)):
            self.assertTrue(snapshot(m)['two_pass_equal'])
            m=Observer();m.drift=True
            with self.assertRaisesRegex(ValueError,'generation changed'):snapshot(m)

    def test_plan_has_inherited_state_controls_before_each_lifecycle_boundary(self):
        labels=[p[0]for p in PHASES]
        self.assertEqual(len(labels),len(set(labels)))
        for name in('restart','death'):
            a=labels.index('before_'+name+'_awp');b=labels.index('before_'+name+'_knife_stripped')
            self.assertLess(a,b)
        self.assertEqual(next(p[1]for p in PHASES if p[0]=='after_respawn_default'),['kill'])
        self.assertFalse(any('attack'in command for phase in PHASES for command in phase[1]))


if __name__=='__main__':unittest.main()
