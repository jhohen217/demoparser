import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from .build_viewmodel_draw_timing_v1 import pack_tree
from .apply_bounded_timing_timeline_v1 import ABSENT, validate_base
from .build_legacy_timing_trace_v1 import append_span,feature_gap,error_code,knife_cooldown_without_fire,body_action_snapshot
from .build_legacy_timing_trace_v1 import observed_burst_redraw, unchanged_inactive_he
from .build_legacy_timing_timeline_pilot_v1 import clock_source_matches
from .elite_draw_timing_v1 import EliteDrawClock, elite_draw_sequence_type
from .grenade_timing_clock_v1 import GrenadeTimingClock
from .legacy_idle_he_c4_v1 import MODE as IDLE_HE_MODE, owned_idle_edge, sequence_type as idle_he_sequence_type
from .legacy_clipped_ak_deploy_v1 import OpeningDeploy, deploy_start
from .legacy_clipped_awp_scope_v1 import settled_unscoped
from .legacy_clipped_knife_attack_v1 import secondary_miss_start
from .legacy_action_return_switch_v1 import retarget_fire_return
from .legacy_cross_slot_gun_drop_v1 import MODE as GUN_DROP_MODE, cross_slot_gun_drop_sequence_type
from .legacy_detached_equipment_v1 import C4_MODE, MOLOTOV_RESTART, SMOKE_CONTINUE, SMOKE_RESTART, c4_drop_events, departure_mode
from .legacy_deleted_grenade_switch_v1 import MODE as DELETED_GRENADE_MODE, deleted_grenade_switch_sequence_type
from .legacy_deleted_idle_switch_v1 import (
    CONTINUE, DRAW, DRAW_RETURN, GRENADE_DRAW_RETURN, RESTART, deleted_idle_switch_sequence_type,
)
from .legacy_reload_drop_switch_v1 import MODE as RELOAD_DROP_MODE, SAME_FIRE, SAME_IDLE, reload_drop_switch_sequence_type
from .legacy_knife_c4_switch_v1 import MODE as KNIFE_C4_MODE, knife_c4_switch_sequence_type
from .legacy_knife_c4_switch_v1 import C4_EXIT_MODE, owned_c4_exit
from .knife_attack_timing_v1 import INTENT_STATES, KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .legacy_knife_contact_policy_v1 import measured_armored_primary
from .legacy_owned_switch_v1 import flash_pin_cancel, flash_throw_to_he
from .legacy_pin_cancel_switch_v1 import CONTINUE as CANCEL_CONTINUE, cancellation_mode
from .legacy_round_replacement_v1 import RoundReplacement, qualified_spawn, round_pickups
from .extract_legacy_timing_signals_v1 import role
from .network_anim_timing_v1 import decode
from .source_knife_opening_v1 import hand_switch_redraw, legacy_spawn_seed, observed_opening_equips, source_spawns
from .source_action_timing_v1 import LinearClipTransitionClock


class LegacyTimingTraceTests(unittest.TestCase):
    def test_new_receiver_clears_only_a_completely_unset_state_and_timestamp(self):
        owner, weapon = 49154, (3, 192, 5)
        state, stamp, holder = (137,), (138,), (2,)
        resets = {weapon: ({owner}, (state, stamp), (holder,))}
        fields = {(weapon, holder): ('CHandle', f'U32({owner})'),
                  (weapon, state): ('uint32', ABSENT), (weapon, stamp): ('float32', ABSENT)}
        writes, counters = {}, Counter()
        args = (693, {}, {}, resets, writes, fields, {owner}, counters)
        with self.assertRaisesRegex(ValueError, 'Absent base scalar'):
            validate_base(*args)
        validate_base(*args, empty_scalar_pair=True)
        self.assertEqual(writes, {(weapon, state): ('u32', 0), (weapon, stamp): ('f32', 0.0)})
        self.assertEqual(counters['cleared_unset_scalar_pair'], 1)
        writes.clear()
        fields[weapon, holder] = ('CHandle', 'U32(49155)')
        validate_base(694, {}, {}, resets, writes, fields, {owner, 49155}, counters, empty_scalar_pair=True)
        self.assertFalse(writes)
        fields[weapon, holder] = ('CHandle', f'U32({owner})')
        fields[weapon, stamp] = ('float32', 'F32(1.0)')
        with self.assertRaisesRegex(ValueError, 'Absent base scalar'):
            validate_base(*args, empty_scalar_pair=True)

    def test_hand_switch_requires_an_advancing_pawn_clock_and_fresh_same_weapon_deploy_lock(self):
        tick, pawn, knife = 5000, 49154, 81923
        fields = dict(m_hOuter=knife,m_hParent=pawn,m_hOwnerEntity=pawn,m_iItemDefinitionIndex=507,
                      m_nNextPrimaryAttackTick=tick+64,m_nNextSecondaryAttackTick=tick+64,
                      m_flNextPrimaryAttackTickRatio=0,m_flNextSecondaryAttackTickRatio=0,
                      m_flTimeSilencerSwitchComplete=(tick+64)/64,m_fLastShotTime=0)
        current = dict(handle=knife,pawn=dict(m_fSwitchedHandednessTime=tick/64),weapon=fields)
        previous = dict(handle=knife,pawn=dict(m_fSwitchedHandednessTime=0),
                        weapon=dict(fields,m_flTimeSilencerSwitchComplete=0))
        args = dict(server_tick=tick,interval=1/64,pawn=pawn)
        self.assertTrue(hand_switch_redraw(previous,current,primary_fire=False,**args))
        self.assertFalse(hand_switch_redraw(dict(previous,pawn={}),current,primary_fire=False,**args))
        self.assertFalse(hand_switch_redraw(dict(previous,pawn=current['pawn']),current,primary_fire=False,**args))
        self.assertFalse(hand_switch_redraw(dict(previous,handle=knife+1),current,primary_fire=False,**args))
        self.assertFalse(hand_switch_redraw(previous,dict(current,weapon=dict(fields,m_nNextSecondaryAttackTick=tick+63)),
                                          primary_fire=False,**args))
        fields['m_fLastShotTime']=(tick-.75)/64
        self.assertTrue(hand_switch_redraw(previous,current,primary_fire=True,**args))
        self.assertFalse(hand_switch_redraw(previous,current,primary_fire=False,**args))
        fields['m_fLastShotTime']=tick/64
        self.assertFalse(hand_switch_redraw(previous,current,primary_fire=True,**args))

    def test_clipped_secondary_miss_excludes_contacts_from_the_previous_primary_lock(self):
        weapon = dict(m_iItemDefinitionIndex=59,m_ePlayerFireEventAttackType=2,m_iClip1=0,
            m_bInReload=False,m_weaponMode=0,m_fLastShotTime=2134.8228,
            m_nNextPrimaryAttackTick=136719,m_nNextSecondaryAttackTick=136719,
            m_flNextPrimaryAttackTickRatio=.796875,m_flNextSecondaryAttackTickRatio=.796875)
        self.assertEqual(secondary_miss_start(weapon,server_tick=136668),136655.796875)
        self.assertIsNone(secondary_miss_start(dict(weapon,m_fLastShotTime=2134.5),server_tick=136668))
        self.assertIsNone(secondary_miss_start(dict(weapon,m_flNextSecondaryAttackTickRatio=.75),server_tick=136668))
        self.assertIsNone(secondary_miss_start(dict(weapon,m_ePlayerFireEventAttackType=0),server_tick=136668))

    def test_deleted_grenade_restart_requires_the_measured_throw_and_successor(self):
        class Base:
            _outgoing = Mock(return_value=(b'base', 'fallback'))

        class Deploy:
            def __init__(self, bank, weapon, *, first_tick, interval, action_scale):
                self.seed = (weapon, first_tick)

            def advance(self, tick, *, strength):
                return dict(payload=(self.seed, tick, strength))

        sequence = deleted_grenade_switch_sequence_type(Base)()
        sequence.bank, sequence.weapon, sequence.kind = None, 'weapon_hegrenade', 'grenade'
        sequence.interval, sequence.scale, sequence.last = 1/64, 1, dict(phase='throw')
        sequence.clock = Deploy(None, 'weapon_hegrenade', first_tick=1, interval=1/64, action_scale=1)
        with patch('tools.upgrader.legacy_deleted_grenade_switch_v1.GrenadeTimingClock', Deploy):
            args = (7, 'grenade', 'deleted_predecessor', 70, 1, 'weapon_flashbang')
            self.assertEqual(sequence._outgoing(*args), ((('weapon_hegrenade', 7), 7, 1), DELETED_GRENADE_MODE))
            self.assertEqual(sequence._outgoing(*args[:-1], 'weapon_decoy'), (b'base', 'fallback'))
            self.assertEqual(sequence._outgoing(7, 'grenade', 'owned', 70, 1, 'weapon_flashbang'), (b'base', 'fallback'))

    def test_c4_equip_carries_the_measured_owned_knife_miss(self):
        class Base:
            _outgoing = Mock(return_value=(b'base', 'fallback'))

        sequence = knife_c4_switch_sequence_type(Base)()
        sequence.kind, sequence.weapon = 'knife', 'weapon_knife_canis'
        sequence.clock = Mock(spec=KnifeAttackClock)
        sequence.clock.state = INTENT_STATES['secondary_miss']
        sequence.clock.advance.return_value = dict(payload=b'knife')
        sequence.last = dict(phase='attack',gameplay_state=sequence.clock.state)
        args = (121,'c4','owned',16384,None,'weapon_c4')
        self.assertEqual(sequence._outgoing(*args), (b'knife',KNIFE_C4_MODE))
        sequence.clock.advance.assert_called_once_with(121,server_tick=16384)
        drop = (121,'c4','dropped_outgoing',16384,None,'weapon_c4')
        self.assertEqual(sequence._outgoing(*drop), (b'base','fallback'))
        sequence.clock.state = INTENT_STATES['secondary_hit']
        sequence.last['gameplay_state'] = sequence.clock.state
        self.assertEqual(sequence._outgoing(*args), (b'base','fallback'))
        sequence.weapon = 'weapon_knife_m9_bayonet'
        sequence.clock = Mock(spec=KnifeIdleClock)
        sequence.clock.advance.return_value = dict(payload=b'primary_miss')
        sequence.last = dict(phase='attack',gameplay_state=INTENT_STATES['primary_miss'])
        self.assertEqual(sequence._outgoing(*args), (b'primary_miss',KNIFE_C4_MODE))
        sequence.clock.advance.assert_called_once_with(121,server_tick=16384)

    def test_owned_c4_exit_requires_a_live_unplaced_cancel_or_abort_return(self):
        handle, wire = 92103, 180108
        before = dict(m_hOuter=handle, m_hOwnerEntity=wire, m_hParent=wire, m_iItemDefinitionIndex=49,
                      m_bStartedArming=True, m_bBombPlacedAnimation=False, m_fArmedTime=1025)
        after = dict(before, m_bStartedArming=False)
        previous = dict(handle=handle, weapon=before)
        departure = dict(handle=handle, fields=after, role='owned', present=True, field_tick=507,
                         generation=dict(class_name='CC4'))
        self.assertEqual(owned_c4_exit(previous, departure, wire=wire, tick=507,
                                     phase='plant', incoming='weapon_glock'), (C4_EXIT_MODE, 'c4_abort'))
        self.assertEqual(owned_c4_exit(dict(previous, weapon=after), departure, wire=wire, tick=507,
                                     phase='abort_return', incoming='weapon_deagle'), (C4_EXIT_MODE, None))
        for bad in (dict(after, m_bBombPlacedAnimation=True), dict(after, m_hParent=0xffffff),
                    dict(after, m_fArmedTime=1026)):
            self.assertIsNone(owned_c4_exit(previous, dict(departure, fields=bad), wire=wire, tick=507,
                                           phase='plant', incoming='weapon_glock'))

    def test_c4_equip_continues_a_source_proven_owned_idle_he(self):
        class Base:
            _outgoing = Mock(return_value=(b'base', 'fallback'))

        handle, bomb, wire = 852506, 2064512, 14975189
        before = dict(m_hOuter=handle, m_hOwnerEntity=wire, m_hParent=wire, m_iItemDefinitionIndex=44,
                      m_nSubclassID=275615371, m_bPinPulled=False, m_fThrowTime=0, m_flThrowStrength=0,
                      m_fLastShotTime=0, m_hSequence=0)
        after = dict(before, m_hSequence=11, m_flSeqStartTime=1825.1563)
        previous = dict(handle=handle, weapon=before)
        departure = dict(handle=handle, role='owned', present=True, field_tick=3183,
                         generation={'class_name': 'CHEGrenade'}, fields=after)
        current = dict(handle=bomb, weapon=dict(m_hOuter=bomb, m_hOwnerEntity=wire, m_hParent=wire,
                      m_iItemDefinitionIndex=49, m_bStartedArming=False, m_bBombPlacedAnimation=False))
        stamp = dict(wire=wire, tick=3183, server_tick=116810)
        self.assertTrue(owned_idle_edge(previous, departure, current, **stamp))
        for bad in (dict(after, m_fThrowTime=1825), dict(after, m_hParent=0xffffff),
                    dict(after, m_flSeqStartTime=1825)):
            self.assertFalse(owned_idle_edge(previous, dict(departure, fields=bad), current, **stamp))

        sequence = idle_he_sequence_type(Base)()
        sequence.handle, sequence.weapon, sequence.interval = handle, 'weapon_hegrenade', 1/64
        sequence.clock = Mock(spec=GrenadeTimingClock)
        sequence.clock.advance.return_value = {'payload': b'continued'}
        sequence.last = dict(tick=3182, phase='idle', gameplay_state=50)
        args = (3183, 'c4', 'owned', 116810, None, 'weapon_c4')
        self.assertEqual(sequence._outgoing(*args), (b'base', 'fallback'))
        sequence.admit_idle_he(previous, departure, current, **stamp)
        self.assertEqual(sequence._outgoing(*args), (b'continued', IDLE_HE_MODE))
        sequence.clock.advance.assert_called_once_with(3183, strength=0)

    def test_flash_throw_to_he_requires_source_launch_deadline_and_holster(self):
        flash, he, wire = 11288698, 852506, 14975189
        former = dict(m_hOuter=flash, m_hParent=wire, m_hOwnerEntity=wire, m_iItemDefinitionIndex=43,
                      m_bPinPulled=False, m_flThrowStrength=1, m_fThrowTime=1855.4938,
                      m_fLastShotTime=1855.3906, m_hSequence=0)
        holstered = dict(former, m_fThrowTime=0, m_hSequence=11, m_flSeqStartTime=1855.5)
        previous = dict(handle=flash, weapon=former)
        departure = dict(handle=flash, role='owned', present=True, field_tick=5125,
                         generation={'class_name': 'CFlashbang'}, fields=holstered)
        incoming = dict(m_hOuter=he, m_hParent=wire, m_hOwnerEntity=wire, m_iItemDefinitionIndex=44,
                        m_bPinPulled=False, m_flThrowStrength=0, m_fThrowTime=0)
        stamp = dict(wire=wire, tick=5125, server_tick=118752)
        self.assertTrue(flash_throw_to_he(previous, departure, dict(handle=he, weapon=incoming), **stamp))
        for invalid in (dict(former, m_fThrowTime=0), dict(former, m_fThrowTime=1855.75),
                        dict(former, m_bPinPulled=True)):
            self.assertFalse(flash_throw_to_he(dict(previous, weapon=invalid), departure,
                                               dict(handle=he, weapon=incoming), **stamp))
        self.assertFalse(flash_throw_to_he(previous, departure,
                                           dict(handle=he, weapon=dict(incoming, m_hOwnerEntity=0xffffff)), **stamp))

    def test_reload_drop_uses_the_measured_gun_departure_sampler_only_during_reload(self):
        class Base:
            _outgoing = Mock(return_value=(b'compiled', 'restart_gun_draw_owned'))

        sequence = reload_drop_switch_sequence_type(Base)()
        sequence.kind, sequence.weapon = 'gun', 'weapon_ak47'
        sequence.last = dict(phase='reload')
        args = (121, 'gun', 'dropped_outgoing', 16384, None, 'weapon_glock')
        self.assertEqual(sequence._outgoing(*args), (b'compiled', RELOAD_DROP_MODE))
        Base._outgoing.assert_called_once_with(121, 'gun', 'owned', 16384, None, 'weapon_glock')
        unmeasured = (*args[:-1], 'weapon_aug')
        self.assertEqual(sequence._outgoing(*unmeasured), (b'compiled', 'restart_gun_draw_owned'))
        Base._outgoing.assert_called_with(*unmeasured)
        sequence.last = dict(phase='idle')
        self.assertEqual(sequence._outgoing(*args), (b'compiled', 'restart_gun_draw_owned'))
        Base._outgoing.assert_called_with(*args)

    def test_same_graph_fire_and_idle_drops_use_the_measured_sample(self):
        class Base:
            _outgoing = Mock(return_value=(b'restart', 'restart_gun_draw_owned'))

        sequence = reload_drop_switch_sequence_type(Base)()
        sequence.kind, sequence.weapon = 'gun', 'weapon_ak47'
        drop = (121, 'gun', 'dropped_outgoing', 16384, None, 'weapon_ak47')
        sequence.last = dict(phase='fire', current_time=.4)
        self.assertEqual(sequence._outgoing(*drop), (b'restart', SAME_FIRE))
        Base._outgoing.assert_called_with(121, 'gun', 'owned', 16384, None, 'weapon_ak47')
        sequence.last = dict(phase='idle', current_time=0)
        self.assertEqual(sequence._outgoing(*drop), (b'restart', SAME_IDLE))
        self.assertTrue({SAME_FIRE,SAME_IDLE} <= sequence.same_graph_previous_modes)
        sequence.last['current_time'] = .1
        self.assertEqual(sequence._outgoing(*drop), (b'restart', 'restart_gun_draw_owned'))
        Base._outgoing.assert_called_with(*drop)

    def test_exact_deletion_routes_use_only_the_measured_settled_graph(self):
        class Base:
            _outgoing = Mock(return_value=(b'base', 'fallback'))

        sequence = deleted_idle_switch_sequence_type(Base)()
        sequence.bank, sequence.weapon, sequence.kind = None, 'weapon_ak47', 'gun'
        sequence.interval, sequence.scale, sequence.last = 1/64, 1, dict(phase='idle', gameplay_state=50)
        sequence.clock = Mock()
        sequence.clock.advance.return_value = dict(payload=b'continue')
        args = (7, 'gun', 'deleted_predecessor', 70, None, 'weapon_usp_silencer')
        with patch('tools.upgrader.legacy_deleted_idle_switch_v1.draw_clock') as draw:
            draw.return_value.advance.return_value = b'restart'
            self.assertEqual(sequence._outgoing(*args), (b'restart', RESTART))
            self.assertEqual(sequence._outgoing(*args[:-1], 'weapon_deagle'), (b'base', 'fallback'))
            sequence.last = dict(phase='return', gameplay_state=50)
            self.assertEqual(sequence._outgoing(*args), (b'base', 'fallback'))
            draw.assert_called_once_with(None, 'weapon_ak47', 'gun', tick=7, interval=1/64, action_scale=1)
        sequence.kind, sequence.weapon = 'grenade', 'weapon_smokegrenade'
        sequence.last = dict(phase='idle', gameplay_state=50)
        self.assertEqual(sequence._outgoing(*args), (b'continue', CONTINUE))
        self.assertEqual(sequence._outgoing(7, 'gun', 'owned', 70, None, 'weapon_usp_silencer'), (b'base', 'fallback'))
        sequence.clock.advance.assert_called_once_with(7, strength=0)

    def test_exact_deleted_draw_preserves_restart_and_return_policies(self):
        class Base:
            _outgoing = Mock(return_value=(b'restart', 'restart_owned_gun_draw'))

        sequence = deleted_idle_switch_sequence_type(Base)()
        sequence.weapon, sequence.kind, sequence.last = 'weapon_awp', 'gun', dict(phase='draw')
        args = (81, 'gun', 'deleted_predecessor', 181, None, 'weapon_usp_silencer')
        self.assertEqual(sequence._outgoing(*args), (b'restart', DRAW))
        Base._outgoing.assert_called_once_with(81, 'gun', 'owned', 181, None, 'weapon_usp_silencer')
        self.assertEqual(sequence._outgoing(*args[:-1], 'weapon_deagle'), (b'restart', 'restart_owned_gun_draw'))
        Base._outgoing.assert_called_with(*args[:-1], 'weapon_deagle')
        sequence.weapon, sequence.last = 'weapon_famas', dict(phase='draw_return')
        sequence.clock = Mock()
        sequence.clock.advance.return_value = dict(payload=b'continue')
        self.assertEqual(sequence._outgoing(*args), (b'continue', DRAW_RETURN))
        sequence.clock.advance.assert_called_once_with(81)
        sequence.clock.advance.reset_mock()
        sequence.kind, sequence.weapon = 'grenade', 'weapon_molotov'
        sequence.last = dict(phase='transition', gameplay_state=50)
        self.assertEqual(sequence._outgoing(*args[:-1], 'weapon_ssg08'), (b'continue', GRENADE_DRAW_RETURN))
        self.assertEqual(sequence._outgoing(*args[:-1], 'weapon_awp'), (b'restart', 'restart_owned_gun_draw'))
        sequence.clock.advance.assert_called_once_with(81, strength=0)

    def test_owned_fire_return_blends_to_draw_at_next_progress_and_finishes(self):
        step = 1/64
        active = LinearClipTransitionClock(first_tick=10, source_duration=.5, target_duration=0,
            transition_duration=.125, interval=step, action_scale=1, initial_time=0)
        clock = SimpleNamespace(clock=active, step=step)
        deploy = SimpleNamespace(draw={'m_flDuration':1}, draw_delta=step)
        active.advance(10)
        active.advance(11)
        self.assertAlmostEqual(retarget_fire_return(clock, deploy, .25), .25+step/.6875)
        for tick in range(12, 17):
            active.advance(tick)
        self.assertEqual(retarget_fire_return(clock, deploy, .25), step)
        active.advance(17)
        with self.assertRaisesRegex(ValueError, 'live fire return'):
            retarget_fire_return(clock, deploy, .25)

    def test_elite_restart_keeps_outgoing_sample_and_only_the_actions_layer(self):
        clip = dict(m_flDuration=1.0, m_syncTrack=dict(m_nStartEventOffset=0, m_syncEvents=[
            dict(m_startTime=dict(m_flValue=0), m_duration=dict(m_flValue=1)),
        ]))
        clock = EliteDrawClock((40, 90, clip, .1, .2), tick=101, interval=1/64, scale=1)
        for tick in range(101, 119):
            row = clock.advance(tick)
        [held] = decode(row['payload'])['root']['children']
        result = decode(clock.restart(119))['root']
        [retiring] = result['children']
        self.assertEqual(retiring['node']['a'], held['node']['b'])
        self.assertEqual(retiring['node']['b']['fraction_u16'], 1024)
        self.assertEqual(retiring['node']['records'], [dict(key=90, tracks=[])])

    def test_exact_previous_clock_source_remains_valid(self):
        path = Path(__file__).with_name('source_weapon_timing_sequence_v1.py').resolve()
        old = dict(path=str(path), bytes=16910,
            sha256='4EB7C2B4C58DF693831EB39260AE919C0E845B1D267FDDC1B772413712D27DB4')
        self.assertTrue(clock_source_matches(old))
        self.assertFalse(clock_source_matches(dict(old, sha256='0'*64)))

    def test_owned_elite_to_knife_selects_the_outgoing_clock_by_phase(self):
        sequence = elite_draw_sequence_type(object)()
        sequence.weapon = 'weapon_elite'
        args = (119, 'knife', 'owned', 10119, None, 'weapon_knife_karambit')
        cases = [('draw', b'restarted', call.restart(119)), ('draw_return', b'continued', call.advance(119)),
                 ('idle', b'continued', call.advance(119))]
        for phase, expected, sampler in cases:
            with self.subTest(phase=phase):
                sequence.last = dict(phase=phase)
                sequence.clock = Mock(spec=EliteDrawClock)
                sequence.clock.restart.return_value = b'restarted'
                sequence.clock.advance.return_value = dict(payload=b'continued')
                self.assertEqual(sequence._outgoing(*args)[0], expected)
                self.assertEqual(sequence.clock.method_calls, [sampler])
        with self.assertRaisesRegex(ValueError, 'Outgoing Elite'):
            sequence._outgoing(119, 'knife', 'detached', 10119, None, 'weapon_knife_karambit')

    def test_draw_drop_uses_measured_sampler_without_changing_unmeasured_departures(self):
        class Base:
            _outgoing = Mock(return_value=(b'word', 'restart_owned_gun_draw'))

        sequence = cross_slot_gun_drop_sequence_type(Base)()
        sequence.weapon, sequence.kind = 'weapon_ak47', 'gun'
        sequence.last = dict(phase='draw')
        args = (500, 'gun', 'dropped_outgoing', 10500, None, 'weapon_usp_silencer')
        self.assertEqual(sequence._outgoing(*args), (b'word', GUN_DROP_MODE))
        Base._outgoing.assert_called_once_with(500, 'gun', 'owned', 10500, None, 'weapon_usp_silencer')

        for phase, target in (('draw', 'weapon_awp'), ('reload', 'weapon_usp_silencer')):
            with self.subTest(phase=phase, target=target):
                sequence.last = dict(phase=phase)
                unknown = (*args[:-1], target)
                self.assertEqual(sequence._outgoing(*unknown), (b'word', 'restart_owned_gun_draw'))
                Base._outgoing.assert_called_with(*unknown)

    def test_c4_drop_requires_unambiguous_pawn_and_bomb_event(self):
        pawn, serial, entity = 230, 890, 253
        wire, handle = pawn | (serial << 14), entity | (966 << 14)
        before = dict(m_hOuter=handle, m_hOwnerEntity=wire, m_hParent=wire, m_iItemDefinitionIndex=49)
        after = dict(before, m_hOwnerEntity=0xffffff, m_hParent=0xffffff)
        previous = dict(handle=handle, weapon=before)
        drop = dict(role='detached', present=True, field_tick=5101, handle=handle, fields=after,
                    generation=dict(class_name='CC4'))
        event = dict(name='bomb_dropped', tick=5101, keys=dict(userid_pawn=pawn | (serial << 15), entindex=entity))
        opts = dict(weapon='weapon_c4', incoming='weapon_glock', phase='idle', wire=wire, tick=5101)
        self.assertEqual(departure_mode(previous, drop, bomb_drops=c4_drop_events([event]), **opts), C4_MODE)
        self.assertIsNone(departure_mode(previous, drop, bomb_drops=c4_drop_events([event, event]), **opts))
        other_event = dict(event, keys=dict(event['keys'], entindex=entity+1))
        self.assertIsNone(departure_mode(previous, drop, bomb_drops=c4_drop_events([other_event]), **opts))

    def test_smoke_drop_changes_clock_only_for_measured_inactive_departures(self):
        wire, handle = 30, 45 | (12 << 14)
        before = dict(m_hOuter=handle, m_iItemDefinitionIndex=45, m_hOwnerEntity=wire, m_hParent=wire,
                      m_bPinPulled=False, m_fThrowTime=0, m_flThrowStrength=0)
        after = dict(before, m_hOwnerEntity=0xffffff, m_hParent=0xffffff)
        previous = dict(handle=handle, weapon=before)
        drop = dict(role='detached', present=True, field_tick=100, handle=handle, fields=after,
                    generation=dict(class_name='CSmokeGrenade'))
        opts = dict(weapon='weapon_smokegrenade', incoming='weapon_ak47', wire=wire, tick=100, bomb_drops=set())
        self.assertEqual(departure_mode(previous, drop, phase='draw', **opts), SMOKE_RESTART)
        self.assertEqual(departure_mode(previous, drop, phase='idle', **opts), SMOKE_CONTINUE)
        self.assertIsNone(departure_mode(previous, drop, phase='transition', **opts))
        for bad in (dict(after, m_fThrowTime=1), dict(after, m_bPinPulled=True), dict(after, m_hParent=wire)):
            self.assertIsNone(departure_mode(previous, dict(drop, fields=bad), phase='draw', **opts))

    def test_molotov_drop_requires_a_detached_unpinned_draw(self):
        wire, handle = 72001, 98903
        before = dict(m_hOuter=handle, m_hOwnerEntity=wire, m_hParent=wire, m_iItemDefinitionIndex=46,
                      m_bPinPulled=False, m_fThrowTime=0, m_flThrowStrength=0)
        after = dict(before, m_hOwnerEntity=0xffffff, m_hParent=0xffffff)
        previous = dict(handle=handle, weapon=before)
        drop = dict(role='detached', present=True, field_tick=125, handle=handle, fields=after,
                    generation=dict(class_name='CMolotovGrenade'))
        options = dict(weapon='weapon_molotov', incoming='weapon_ak47', wire=wire, tick=125, bomb_drops=set())
        self.assertEqual(departure_mode(previous, drop, phase='draw', **options), MOLOTOV_RESTART)
        self.assertIsNone(departure_mode(previous, drop, phase='idle', **options))
        for bad in (dict(after, m_bPinPulled=True), dict(after, m_hOwnerEntity=wire), dict(after, m_hOuter=handle+1)):
            self.assertIsNone(departure_mode(previous, dict(drop, fields=bad), phase='draw', **options))

    def test_flash_cancel_requires_same_owned_generation_and_no_scheduled_throw(self):
        handle, owner = 129 | (122 << 14), 11288902
        before = dict(m_hOuter=handle, m_hOwnerEntity=owner, m_hParent=owner, m_iItemDefinitionIndex=43,
                      m_bPinPulled=True, m_fThrowTime=0, m_flThrowStrength=1, m_fLastShotTime=2218.2969)
        after = dict(before, m_bPinPulled=False, m_fLastShotTime=2218.3125, m_flSeqStartTime=2218.3125)
        previous = dict(handle=handle, weapon=before)
        departure = dict(handle=handle, fields=after, role='owned', field_tick=5305,
                         present=True, generation=dict(class_name='CFlashbang'))
        clock = dict(wire=owner, tick=5305, server_tick=141972)
        self.assertTrue(flash_pin_cancel(previous, departure, **clock))
        for field, value in (('m_bPinPulled', True), ('m_fThrowTime', 2218.4), ('m_flThrowStrength', 0.5),
                             ('m_flSeqStartTime', 2218.2969), ('m_hParent', 0xffffff), ('m_hOuter', handle+1)):
            with self.subTest(field=field):
                self.assertFalse(flash_pin_cancel(previous, dict(departure, fields=dict(after, **{field: value})), **clock))
        self.assertFalse(flash_pin_cancel(previous, dict(departure, present=False), **clock))
        self.assertFalse(flash_pin_cancel(previous, dict(departure, field_tick=5304), **clock))
        self.assertFalse(flash_pin_cancel(previous, dict(departure, role='detached'), **clock))

    def test_weak_flash_cancel_requires_zero_shot_clock_and_unchanged_ownership(self):
        handle, wire = 92103, 180108
        before = dict(m_hOuter=handle, m_hOwnerEntity=wire, m_hParent=wire, m_iItemDefinitionIndex=43,
                      m_bPinPulled=True, m_fThrowTime=0, m_flThrowStrength=0, m_fLastShotTime=0)
        after = dict(before, m_bPinPulled=False, m_flSeqStartTime=1024)
        previous = dict(handle=handle, weapon=before)
        departure = dict(handle=handle, fields=after, role='owned', present=True, field_tick=507,
                         generation=dict(class_name='CFlashbang'))
        opts = dict(old='weapon_flashbang', new='weapon_awp', phase='ready', wire=wire, tick=507, server_tick=65536)
        self.assertEqual(cancellation_mode(previous, departure, **opts), CANCEL_CONTINUE)
        for bad in (dict(after, m_fLastShotTime=1024), dict(after, m_fThrowTime=1025),
                    dict(after, m_hOwnerEntity=0xffffff), dict(after, m_bPinPulled=True)):
            self.assertIsNone(cancellation_mode(previous, dict(departure, fields=bad), **opts))

    def test_clipped_awp_scope_clock_retains_observed_deadlines(self):
        weapon = dict(m_iItemDefinitionIndex=9, m_hSequence=5, m_zoomLevel=0, m_weaponMode=0,
                      m_bInReload=False, m_nNextPrimaryAttackTick=900, m_flNextPrimaryAttackTickRatio=0,
                      m_nNextSecondaryAttackTick=990, m_flNextSecondaryAttackTickRatio=.5,
                      m_fLastShotTime=800/64, m_flSeqStartTime=810/64, m_flTimeSilencerSwitchComplete=900/64)
        state = dict(weapon=weapon, pawn=dict(m_bIsScoped=False))
        options = dict(server_tick=1000, interval=1/64, profile=dict(scope_cooldown_seconds=.3))
        result = settled_unscoped(state, **options)
        self.assertAlmostEqual(result['timestamp'], 990.5/64 - .3, places=6)
        self.assertEqual(result['readiness_weapon']['m_nNextSecondaryAttackTick'], 900)
        self.assertEqual(weapon['m_nNextSecondaryAttackTick'], 990)
        for field, value in (('m_zoomLevel', 1), ('m_hSequence', 21), ('m_bInReload', True),
                             ('m_nNextSecondaryAttackTick', 1001), ('m_flTimeSilencerSwitchComplete', 901/64)):
            with self.subTest(field=field):
                self.assertIsNone(settled_unscoped(dict(state, weapon=dict(weapon, **{field: value})), **options))

    def test_clipped_ak_deploy_ignores_stale_reload_visual_only_with_reset_clock_evidence(self):
        weapon = dict(m_iItemDefinitionIndex=7, m_hOuter=9, m_hOwnerEntity=12, m_hSequence=3,
                      m_iClip1=30, m_bInReload=False, m_bReloadVisuallyComplete=True, m_bBurstMode=False,
                      m_weaponMode=0, m_nNextPrimaryAttackTick=1064, m_nNextSecondaryAttackTick=1064,
                      m_flNextPrimaryAttackTickRatio=0, m_flNextSecondaryAttackTickRatio=0,
                      m_fLastShotTime=970/64, m_flSeqStartTime=990/64, m_flTimeSilencerSwitchComplete=1064/64)
        state = dict(handle=9, pawn=dict(m_iHealth=46, m_lifeState=0, m_hActiveWeapon=9), weapon=weapon)
        options = dict(pawn_wire=12, server_tick=1025, interval=1/64)
        self.assertEqual(deploy_start(state, **options), 1000)
        for field, value in (('m_bInReload', True), ('m_bReloadVisuallyComplete', False), ('m_hSequence', 20),
                             ('m_nNextSecondaryAttackTick', 1063), ('m_flTimeSilencerSwitchComplete', 1063/64),
                             ('m_hOuter', 8), ('m_fLastShotTime', 1000/64)):
            with self.subTest(field=field):
                self.assertIsNone(deploy_start(dict(state, weapon=dict(weapon, **{field: value})), **options))

    def test_clipped_deploy_warms_on_server_time_and_waits_for_static_idle(self):
        state = dict(handle=9, weapon=dict(m_iClip1=30))
        identity = (12, 45, 7)
        sequence = Mock()
        sequence.advance.side_effect = lambda **args: dict(tick=args['tick'], payload=b'draw',
            phase='draw' if args['tick']<1057 else 'idle', gameplay_state=11 if args['tick']<1057 else 50)
        clock = OpeningDeploy(sequence, identity=identity, start=1000, first_server_tick=1056, state=state)
        self.assertEqual(sequence.advance.call_args_list[0].kwargs['seed'], 'draw')
        self.assertEqual(sequence.advance.call_args_list[-1].kwargs['tick'], 1055)
        self.assertEqual(clock.advance(state, tick=1, server_tick=1056)['tick'], 1)
        self.assertEqual(clock.timestamp, 1000/64)
        self.assertEqual(clock.advance(state, tick=2, server_tick=1057)['gameplay_state'], 50)
        self.assertEqual(clock.timestamp, 1057/64)
        self.assertFalse(clock.ready_for_idle)
        clock.advance(state, tick=3, server_tick=1058)
        self.assertTrue(clock.ready_for_idle)
        changed = dict(state, weapon=dict(m_iClip1=29))
        with self.assertRaisesRegex(ValueError, 'unchanged source weapon state'):
            clock.advance(changed, tick=4, server_tick=1059)

    def test_round_pickup_must_follow_a_unique_spawn_for_the_same_pawn_generation(self):
        wire = 42 | (7 << 14)
        roster = [dict(pawn=42, pawn_wire=wire)]
        opening = dict(tick=80, name='round_prestart', keys={})
        spawn = dict(tick=80, name='player_spawn', keys=dict(userid=1, userid_pawn=42 | (7 << 15)))
        equip = dict(tick=80, name='item_equip', keys=dict(userid=1, item='glock'))
        pickup = dict(tick=80, name='item_pickup', keys=dict(userid=1, item='glock', defindex=4))
        self.assertEqual(round_pickups([opening, spawn, equip, pickup], roster), {(wire, 80): {4}})
        self.assertEqual(round_pickups([opening, pickup, spawn, equip], roster), {(wire, 80): set()})
        self.assertEqual(round_pickups([opening, spawn, spawn, equip, pickup], roster), {})
        self.assertEqual(round_pickups([spawn, opening, equip, pickup], roster), {})

    def test_round_draw_requires_the_exact_create_and_original_creation_clock(self):
        wire, handle, prior = 42, 12 | (7 << 14), 88
        old = dict(handle=prior, role='deleted_predecessor', present=False, field_tick=79,
                   fields=dict(m_hOuter=prior, m_hOwnerEntity=wire, m_iItemDefinitionIndex=4))
        weapon = dict(m_hOuter=handle, m_hOwnerEntity=wire, m_iItemDefinitionIndex=4,
                      m_hSequence=0, m_fLastShotTime=0, m_flSeqStartTime=999/64)
        state = dict(handle=handle, pawn=dict(m_iHealth=100, m_lifeState=0), weapon=weapon)
        create = dict(tick=80, kind='create', checkpoint=False, entity=12, serial=7)
        options = dict(tick=80, server_tick=1000, wire=wire, state=state, outgoing=old,
                       incoming_events=[create], pickup_items={4}, old_kind='gun')
        self.assertTrue(qualified_spawn(**options))
        self.assertFalse(qualified_spawn(**dict(options, incoming_events=[dict(create, serial=6)])))
        self.assertFalse(qualified_spawn(**dict(options, outgoing=dict(old, field_tick=78))))
        self.assertFalse(qualified_spawn(**dict(options, pickup_items={61})))
        weapon['m_iItemDefinitionIndex'] = 32
        for old_item in (1, 32):
            departure = dict(old, fields=dict(old['fields'], m_iItemDefinitionIndex=old_item))
            self.assertTrue(qualified_spawn(**dict(options, outgoing=departure, pickup_items={32})))
        self.assertFalse(qualified_spawn(**dict(options, pickup_items={32})))
        weapon['m_iItemDefinitionIndex'] = 4
        weapon['m_flSeqStartTime'] = 997/64
        self.assertFalse(qualified_spawn(**options))

    def test_same_graph_round_draw_carries_the_retiring_child_time_once(self):
        def payload(a, b):
            def time(value):
                return dict(code_u8=0, fraction_u16=value)
            child = dict(a=time(a), b=time(b), records=[], children=[])
            return pack_tree(dict(a=time(b), b=time(b), records=[], children=[dict(key=34, node=child)]))

        old = dict(handle=88, fields=dict(m_iItemDefinitionIndex=4, m_iClip1=20))
        identity = (42, 45, 7)
        sequence = Mock(handle=88, weapon='weapon_glock', last=dict(tick=79, phase='idle', gameplay_state=50))
        retiring = payload(840, 1090)
        sequence.advance.return_value = dict(phase='idle', gameplay_state=50, payload=retiring)
        edge = RoundReplacement(sequence, identity=identity, tick=80, server_tick=1000,
                                outgoing=old, incoming_handle=99, incoming_item=4, incoming_kind='gun')
        spawn = edge.spawn_row()
        self.assertEqual((spawn['payload'], spawn['gameplay_state']), (retiring, 11))
        self.assertIsNone(spawn['outgoing_gameplay_state'])
        independent = dict(phase='draw', gameplay_state=11, payload=payload(0, 1024), outgoing_gameplay_state=None)
        first = edge.finish(independent, tick=81, handle=99, kind='gun')
        [child] = decode(first['payload'])['root']['children']
        self.assertEqual((child['node']['a']['fraction_u16'], child['node']['b']['fraction_u16']), (1090, 1024))
        self.assertEqual(independent['payload'], payload(0, 1024))
        sequence.advance.assert_called_once_with(tick=80, identity=identity, weapon_handle=88,
                                                  weapon='weapon_glock', ammo=20, server_tick=1000)
        with self.assertRaisesRegex(ValueError, 'exact first incoming draw'):
            edge.finish(independent, tick=82, handle=99, kind='gun')

    def test_round_glock_fire_restarts_only_the_measured_single_shot_departure(self):
        identity = (42, 45, 7)
        sequence = Mock(handle=88, kind='gun', weapon='weapon_glock',
                        last=dict(tick=79, phase='fire', gameplay_state=100))
        sequence.advance.return_value = dict(phase='fire', gameplay_state=100, payload=b'fire')
        fields = dict(m_iItemDefinitionIndex=4, m_iClip1=19, m_bBurstMode=False)
        options = dict(identity=identity, tick=80, server_tick=1000, incoming_handle=99,
                       incoming_item=61, incoming_kind='gun')
        edge = RoundReplacement(sequence, outgoing=dict(handle=88, fields=fields), **options)
        self.assertEqual(edge.mode, 'restart_child')
        self.assertEqual(edge.spawn_row()['payload'], b'fire')
        sequence.advance.assert_called_once_with(tick=80, identity=identity, weapon_handle=88,
                                                  weapon='weapon_glock', ammo=19, server_tick=1000)
        for unmeasured in (dict(fields, m_iClip1=18), dict(fields, m_bBurstMode=True)):
            edge = RoundReplacement(sequence, outgoing=dict(handle=88, fields=unmeasured), **options)
            self.assertIsNone(edge.mode)

    def test_round_t_knife_carries_secondary_miss_and_secondary_hit_return(self):
        identity = (42, 45, 7)
        old = dict(handle=88, fields=dict(m_iItemDefinitionIndex=59, m_iClip1=0))
        options = dict(identity=identity, tick=80, server_tick=1000, outgoing=old, incoming_handle=99,
                       incoming_item=4, incoming_kind='gun')
        miss, hit = INTENT_STATES['secondary_miss'], INTENT_STATES['secondary_hit']
        for phase, state, attack, mode in (
            ('attack', miss, miss, 'carry_child'),
            ('attack_return', 50, hit, 'carry_child'),
            ('attack_return', 50, miss, None),
        ):
            clock = Mock(spec=KnifeAttackClock, state=attack)
            sequence = Mock(handle=88, kind='knife', weapon='weapon_knife_t', clock=clock,
                            last=dict(tick=79, phase=phase, gameplay_state=state))
            sequence.advance.return_value = dict(phase=phase, gameplay_state=state, payload=b'knife')
            self.assertEqual(RoundReplacement(sequence, **options).mode, mode)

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

    def test_checkpoint_equip_starts_draw_only_with_the_current_generations_and_deploy_lock(self):
        pawn, knife, origin = 42 | (7 << 14), 75 | (9 << 14), 3000
        signals = dict(checkpoints=[0],observed_ticks=[1],origin=origin,interval=1/64)
        fields = dict(m_iItemDefinitionIndex=507,m_hOwnerEntity=pawn,m_hParent=pawn,
                      m_nNextPrimaryAttackTick=3064,m_nNextSecondaryAttackTick=3064,
                      m_flTimeSilencerSwitchComplete=3064/64,m_flNextPrimaryAttackTickRatio=0,
                      m_flNextSecondaryAttackTickRatio=0)
        witness = dict(handle=knife,fields=fields,ownership_verified=True,full_generation_verified=True,
                       generation=dict(class_name='CKnife',checkpoint=True,tick=0,entity=75,serial=9))
        intents = dict(opening=[dict(actor=dict(controller=2,pawn_wire=pawn),weapon=witness,
                                    pawn_state=dict(m_hActiveWeapon=knife))])
        equip = dict(tick=0,name='item_equip',keys=dict(userid=1,item='knife'))
        self.assertEqual(observed_opening_equips([equip],signals,intents),
                         {pawn:dict(item=507,handle=knife,draw_tick=0,timestamp=origin/64)})
        for events in ([],[equip,equip],[equip,dict(tick=0,name='player_spawn',keys=dict(userid=1))]):
            self.assertEqual(observed_opening_equips(events,signals,intents), {})
        fields['m_flTimeSilencerSwitchComplete'] -= 1/64
        self.assertEqual(observed_opening_equips([equip],signals,intents), {})


if __name__=='__main__':unittest.main()
