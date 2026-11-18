import unittest

from .build_legacy_timing_trace_v1 import append_span,feature_gap,error_code,knife_cooldown_without_fire,body_action_snapshot
from .extract_legacy_timing_signals_v1 import role


class LegacyTimingTraceTests(unittest.TestCase):
    def test_known_incoming_phase_does_not_promote_an_unqualified_outgoing_recipe(self):
        row=dict(phase='draw')
        result=body_action_snapshot(row,'gap','unknown_outgoing_context',seed='draw',
            weapon='weapon_ak47',kind='gun',handle=123)
        self.assertTrue(result['current_phase_available']);self.assertTrue(result['outgoing_unqualified'])
        self.assertFalse(result['complete_weapon_recipe_available'])
        for reason,seed in (('gameplay_timestamp','draw'),('scope','draw'),('unknown_outgoing_context',None)):
            result=body_action_snapshot(row,'gap',reason,seed=seed,weapon='weapon_ak47',kind='gun',handle=123)
            self.assertFalse(result['current_phase_available']);self.assertIsNone(result['phase'])

    def test_eventless_knife_cooldown_is_not_silently_treated_as_idle(self):
        before=dict(m_fLastShotTime=10,m_nNextPrimaryAttackTick=1030,m_nNextSecondaryAttackTick=1030)
        after=dict(before,m_nNextPrimaryAttackTick=1114,m_nNextSecondaryAttackTick=1114)
        self.assertTrue(knife_cooldown_without_fire(before,after,server_tick=1050,interval=1/64))
        self.assertFalse(knife_cooldown_without_fire(before,dict(after,m_fLastShotTime=11),server_tick=1050,interval=1/64))

    def test_future_generic_silencer_clock_is_not_an_action_without_other_evidence(self):
        self.assertIsNone(feature_gap(dict(m_bIsScoped=False,m_bIsLookingAtWeapon=False,
            m_bIsHoldingLookAtWeapon=False),dict(m_flTimeSilencerSwitchComplete=2156.671,m_bSilencerOn=False)))
        self.assertEqual(feature_gap(dict(m_bIsScoped=True),{}),'scope')

    def test_dead_null_and_live_owned_snapshots_have_distinct_roles(self):
        self.assertEqual(role(0xffffff,dict(m_iHealth=0,m_lifeState=2),None,100),'dead_no_weapon')
        self.assertEqual(role(7,dict(m_iHealth=100,m_lifeState=0),dict(m_hOwnerEntity=100),100),'live_owned')
        self.assertEqual(role(7,dict(m_iHealth=100,m_lifeState=0),dict(m_hOwnerEntity=101),100),'active_detached')

    def test_gap_runs_preserve_both_tick_extent_and_cause(self):
        spans=[]
        for tick,status,reason in ((1,'gap','knife_action'),(2,'gap','knife_action'),
            (3,'built_pending_native',None),(4,'gap','scope')):append_span(spans,tick,status,reason)
        self.assertEqual([(s['start'],s['end']) for s in spans],[(1,2),(3,3),(4,4)])
        self.assertEqual(error_code(ValueError('Knife action needs its own source-intent clock')),'knife_action')


if __name__=='__main__':unittest.main()
