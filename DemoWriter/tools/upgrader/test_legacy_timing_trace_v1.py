import unittest

from .build_legacy_timing_trace_v1 import append_span,feature_gap,error_code,knife_cooldown_without_fire,body_action_snapshot
from .build_legacy_timing_trace_v1 import observed_burst_redraw, unchanged_inactive_he
from .legacy_knife_contact_policy_v1 import measured_armored_primary
from .extract_legacy_timing_signals_v1 import role
from .source_knife_opening_v1 import legacy_spawn_seed, source_spawns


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

    def test_burst_redraw_requires_an_observed_switch_and_a_full_idle_magazine(self):
        previous = dict(handle=71, weapon=dict(m_iItemDefinitionIndex=9))
        weapon = dict(m_bBurstMode=True, m_iClip1=20, m_bInReload=False)
        state = dict(handle=42, weapon=weapon)
        hold = dict(start=80, draw_intent_observed=True)
        observed = {79, 80}
        self.assertTrue(observed_burst_redraw(previous, state, hold, 80, observed))
        self.assertFalse(observed_burst_redraw(previous, state, hold, 80, {80}))
        self.assertFalse(observed_burst_redraw(previous, state, hold, 81, {80, 81}))
        self.assertFalse(observed_burst_redraw(dict(previous, handle=42), state, hold, 80, observed))
        for change in ({'m_iClip1': 19}, {'m_bBurstMode': False}, {'m_bInReload': True}):
            changed = dict(state, weapon=dict(weapon, **change))
            self.assertFalse(observed_burst_redraw(previous, changed, hold, 80, observed))

    def test_legacy_he_reload_requires_unchanged_inactive_grenade_fields(self):
        idle = dict(m_iItemDefinitionIndex=44, m_bPinPulled=False, m_bInReload=False,
                    m_bRedraw=False, m_fThrowTime=0.0, m_hSequence=11)
        self.assertTrue(unchanged_inactive_he(idle, dict(idle)))
        self.assertFalse(unchanged_inactive_he(idle, dict(idle, m_hSequence=12)))
        for change in ({'m_bPinPulled': True}, {'m_bInReload': True}, {'m_bRedraw': True},
                       {'m_fThrowTime': 1.0}, {'m_iItemDefinitionIndex': 45}):
            active = dict(idle, **change)
            self.assertFalse(unchanged_inactive_he(active, dict(active)))

    def test_measured_armored_contact_requires_exact_item_damage_and_hit_cooldown(self):
        before = dict(m_fLastShotTime=1.)
        after = dict(m_iItemDefinitionIndex=42, m_fLastShotTime=2.,
                     m_nNextPrimaryAttackTick=160, m_nNextSecondaryAttackTick=160)
        profiles = {(42, 'primary_hit', (34, 3)): object()}
        options = dict(primary_fire=True, server_tick=129, interval=1/64)
        self.assertEqual(measured_armored_primary(profiles, before, after, (34, 3), **options), 'primary_hit')
        self.assertIsNone(measured_armored_primary(profiles, before, after, (21, 1), **options))
        self.assertIsNone(measured_armored_primary(profiles, before,
            dict(after, m_iItemDefinitionIndex=508), (34, 3), **options))
        self.assertIsNone(measured_armored_primary(profiles, before, after, (34, 3),
            **dict(options, primary_fire=False)))
        with self.assertRaisesRegex(ValueError, 'hit cooldown'):
            missed = dict(after, m_nNextPrimaryAttackTick=153, m_nNextSecondaryAttackTick=153,
                          m_flNextPrimaryAttackTickRatio=.6, m_flNextSecondaryAttackTickRatio=.6)
            measured_armored_primary(profiles, before, missed, (34, 3), **options)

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

    def test_opening_knife_requires_ordered_events_and_the_exact_generation(self):
        pawn = 42 | (7 << 14)
        knife = 27 | (12 << 14)
        signals = dict(checkpoints=[0, 2], observed_ticks=[2], interval=1/64)
        events = [
            dict(tick=0, name='player_spawn', keys=dict(userid=1, userid_pawn=42 | (7 << 15))),
            dict(tick=0, name='item_equip', keys=dict(userid=1, item='knife')),
            dict(tick=0, name='item_pickup', keys=dict(userid=1, item='knife', defindex=59)),
        ]
        witness = dict(handle=knife, generation=dict(class_name='CKnife', tick=0, kind='create',
            checkpoint=True, entity=27, serial=12), fields=dict(m_iItemDefinitionIndex=59),
            ownership_verified=True, full_generation_verified=True)
        opening = dict(actor=dict(controller=2, pawn=42, pawn_wire=pawn),
            weapon=witness, pawn_state=dict(m_hActiveWeapon=knife))
        intents = dict(opening=[opening])
        self.assertEqual(source_spawns(events, signals, intents, {59}),
            {pawn: dict(item=59, handle=knife, spawn_tick=0)})
        self.assertEqual(source_spawns(events[::-1], signals, intents, {59}), {})
        self.assertEqual(source_spawns(events, signals, intents, {42}), {})
        witness['generation']['serial'] += 1
        self.assertEqual(source_spawns(events, signals, intents, {59}), {})

    def test_opening_knife_first_evaluation_uses_a_distinct_spawn_timestamp(self):
        anchor = dict(item=59, handle=400, spawn_tick=0)
        clock = dict(pawn=900, origin=5701, interval=1/64, draw_delay=1)
        state = dict(handle=400, pawn=dict(m_iHealth=100, m_lifeState=0), weapon=dict(
            m_iItemDefinitionIndex=59, m_hOuter=400, m_hOwnerEntity=900, m_hSequence=0,
            m_fLastShotTime=0, m_flSeqStartTime=5700/64, m_nNextPrimaryAttackTick=5764,
            m_nNextSecondaryAttackTick=5764, m_flNextPrimaryAttackTickRatio=0,
            m_flNextSecondaryAttackTickRatio=0))
        self.assertEqual(legacy_spawn_seed(anchor, state, **clock),
            dict(anchor, draw_tick=1, timestamp=5701/64, original_creation_clock=5700))
        state['weapon']['m_nNextPrimaryAttackTick'] += 1
        self.assertIsNone(legacy_spawn_seed(anchor, state, **clock))


if __name__=='__main__':unittest.main()
