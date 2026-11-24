import unittest
from unittest.mock import Mock, patch

from .knife_attack_timing_v1 import KnifeAttackClock
from .knife_idle_timing_v1 import KnifeIdleClock
from .legacy_ak_draw_drop_v1 import ak_draw_drop_sequence_type
from .legacy_knife_idle_switch_v1 import MODE, knife_idle_switch_sequence_type
from .source_weapon_timing_sequence_v1 import SourceWeaponTimingSequence
from .test_source_action_timing_v1 import gun_fixture
from .test_viewmodel_timing_sequence_v1 import knife_inputs
from .viewmodel_timing_sequence_v1 import DrawIdleClock


def fixture():
    root,graph,shoot=gun_fixture()
    profile=dict(shoot=shoot,reload=dict(shoot,m_flDuration=2),
        idle=dict(shoot,m_flDuration=0,m_nNumFrames=1),attack_state=25,actions_state=50,
        attack_complete_remaining=.1,return_duration=.2,attack_to_reload_duration=.2,
        reload_transition_duration=.2,reload_return_duration=.2,reload_add_ammo_time=.5)
    class Bank:
        def get(self,name):return root
        def weapon(self,name):return root,graph,{}
    sequence=SourceWeaponTimingSequence(Bank(),pawn_index=421,class_id=45,serial=671,
        interval=1/64,action_scale=1,empty_overlay_tracks=True)
    return sequence,profile


def advance(sequence,tick=1,**values):
    args=dict(tick=tick,identity=(421,45,671),weapon_handle=123,
        weapon='weapon_fiveseven',ammo=None)
    args.update(values);return sequence.advance(**args)


class SourceWeaponTimingSequenceTests(unittest.TestCase):
    def test_standalone_knife_uses_its_own_graph_slot_and_default_variation(self):
        args = knife_inputs()
        root, graph = args[:2]
        weapon = 'weapon_knife_butterfly'
        root['m_nodes'][1]['m_comparisionIDs'] = [weapon]
        root['m_nodePaths'][86] = 'WPN/Knives/SM/Butterfly/KnifeGraph'
        root['m_resources'][0] = 'animation/graphs/viewmodel/viewmodel_knife_butterfly.vnmgraph'
        graph['m_variationID'] = 'Default'
        bank = Mock()
        bank.get.return_value = root
        self.assertEqual(SourceWeaponTimingSequence.weapon_kind(bank, weapon), 'knife')
        args[-1] = weapon
        options = dict(first_held_tick=1, interval=1/64, action_scale=1)
        self.assertTrue(DrawIdleClock(*args, **options).advance(1))
        graph['m_variationID'] = 'm9'
        with self.assertRaisesRegex(ValueError, 'variation'):
            DrawIdleClock(*args, **options)
        graph['m_variationID'] = 'Default'
        root['m_nodePaths'][86] = 'WPN/Other/SM/OtherGraph'
        with self.assertRaisesRegex(ValueError, 'clock family'):
            SourceWeaponTimingSequence.weapon_kind(bank, weapon)
        with self.assertRaisesRegex(ValueError, 'variation'):
            DrawIdleClock(*args, **options)

    def test_idle_variation_departure_advances_owned_knife_once(self):
        sequence, _ = fixture()
        legacy = knife_idle_switch_sequence_type(SourceWeaponTimingSequence)(sequence.bank,
            pawn_index=421, class_id=45, serial=671, interval=1/64, action_scale=1, empty_overlay_tracks=True)
        legacy.kind = 'knife'
        legacy.weapon = 'weapon_knife_canis'
        idle = Mock(spec=KnifeIdleClock)
        for clock, phase, family, weapon in (
                (idle, 'idle_breaker_enter', 'grenade', 'weapon_hegrenade'),
                (idle, 'idle_breaker', 'c4', 'weapon_c4'),
                (Mock(spec=KnifeAttackClock, idle=idle), 'idle_breaker_return', 'gun', 'weapon_ak47')):
            with self.subTest(phase=phase):
                clock.reset_mock()
                clock.advance.return_value = {'payload': b'continued'}
                legacy.clock = clock
                legacy.last = {'phase': phase, 'gameplay_state': 50}
                result = legacy._outgoing(401, family, 'owned', 1401, None, weapon)
                self.assertEqual(result, (b'continued', MODE))
                clock.advance.assert_called_once_with(401, server_tick=1401)

    def test_idle_variation_departure_preserves_unqualified_contexts(self):
        sequence, _ = fixture()
        legacy = knife_idle_switch_sequence_type(SourceWeaponTimingSequence)(sequence.bank,
            pawn_index=421, class_id=45, serial=671, interval=1/64, action_scale=1, empty_overlay_tracks=True)
        legacy.kind = 'knife'
        legacy.clock = Mock(spec=KnifeIdleClock)
        with patch.object(SourceWeaponTimingSequence, '_outgoing', return_value=(b'base', 'unchanged')) as base:
            for weapon, phase, family, role in (
                    ('weapon_knife_canis', 'idle_breaker_enter', 'c4', 'owned'),
                    ('weapon_knife_canis', 'idle_breaker', 'gun', 'dropped_outgoing'),
                    ('weapon_knife_canis', 'attack_return', 'gun', 'owned'),
                    ('weapon_knife_butterfly', 'idle_breaker', 'gun', 'owned')):
                legacy.weapon = weapon
                legacy.last = {'phase': phase, 'gameplay_state': 50}
                self.assertEqual(legacy._outgoing(401, family, role, 1401, None, 'incoming'),
                                 (b'base', 'unchanged'))
                base.assert_called_with(401, family, role, 1401, None, 'incoming')
        legacy.clock.advance.assert_not_called()

    def test_t_knife_can_leave_idle_return_for_smoke_on_calibrated_build(self):
        base = Mock()

        class Base:
            _outgoing = base

        base.return_value = b'base', 'unchanged'
        args = (401, 'grenade', 'owned', 1401, 0, 'weapon_smokegrenade')
        for enabled in (True, False):
            with self.subTest(calibrated=enabled):
                sequence = knife_idle_switch_sequence_type(Base, t_smoke_return=enabled)()
                sequence.kind, sequence.weapon = 'knife', 'weapon_knife_t'
                sequence.last = {'phase': 'idle_breaker_return', 'gameplay_state': 50}
                sequence.clock = Mock(spec=KnifeAttackClock, idle=Mock(spec=KnifeIdleClock))
                sequence.clock.advance.return_value = {'payload': b'continued'}
                self.assertEqual(sequence._outgoing(*args), (b'continued', MODE) if enabled else base.return_value)
                self.assertEqual(sequence._outgoing(*args[:-1], 'weapon_hegrenade'), base.return_value)
                self.assertEqual(sequence.clock.advance.call_count, int(enabled))

    def test_legacy_dropped_ak_reuses_draw_restart_only_on_the_measured_edge(self):
        sequence, _ = fixture()
        legacy = ak_draw_drop_sequence_type(SourceWeaponTimingSequence)(sequence.bank,
            pawn_index=421, class_id=45, serial=671, interval=1/64, action_scale=1, empty_overlay_tracks=True)
        legacy.weapon = 'weapon_ak47'
        legacy.last = {'phase': 'draw'}
        legacy.clock = Mock(first=100)
        with patch.object(SourceWeaponTimingSequence, '_outgoing', return_value=(b'recipe', 'restart_owned_gun_draw')) as builder:
            self.assertEqual(legacy._outgoing(121,'gun','dropped_outgoing',1000,None,'weapon_glock'),
                             (b'recipe','restart_dropped_ak_draw'))
            builder.assert_called_once_with(121,'gun','owned',1000,None,'weapon_glock')
            legacy._outgoing(125,'gun','dropped_outgoing',1004,None,'weapon_glock')
            self.assertEqual(builder.call_args.args[2], 'dropped_outgoing')

    def test_dropped_c4_draw_rule_only_applies_to_qualified_ak_switch(self):
        sequence,_=fixture()
        sequence.kind='c4'
        sequence.clock=Mock()
        sequence.clock.advance.return_value={'payload':b'embedded'}
        for weapon,phase in [('weapon_m4a1','draw'),('weapon_ak47','draw_return'),('weapon_ak47','idle')]:
            with self.subTest(weapon=weapon,phase=phase):
                sequence.last={'phase':phase}
                with self.assertRaisesRegex(ValueError,'Outgoing C4'):
                    sequence._outgoing(11,'gun','dropped_outgoing',20000,None,weapon)
        sequence.clock.advance.assert_not_called()
        sequence.last={'phase':'draw'}
        self.assertEqual(sequence._outgoing(11,'gun','dropped_outgoing',20000,None,'weapon_ak47'),
                         (b'embedded','drop_embedded_c4_draw'))
        sequence.clock.advance.assert_called_once_with(11)

    def test_reload_to_grenade_does_not_accept_an_unqualified_dropped_gun(self):
        sequence,profile=fixture()
        with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
            advance(sequence,seed='static_idle');advance(sequence,2,action='reload')
            with patch('tools.upgrader.source_weapon_timing_sequence_v1.compiled_kind',return_value='grenade'):
                with self.assertRaisesRegex(ValueError,'Outgoing gun action/draw'):
                    advance(sequence,3,weapon_handle=124,weapon='weapon_hegrenade',seed='draw',
                        outgoing_disposition='dropped_outgoing')
            self.assertEqual(sequence.clock.next_tick,3)

    def test_c4_support_does_not_turn_reload_or_dropped_gun_contexts_into_idle(self):
        for dropped in(False,True):
            sequence,profile=fixture()
            with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
                advance(sequence,seed='static_idle')
                tick=2
                if not dropped:
                    advance(sequence,2,action='reload');tick=3
                with self.assertRaises(ValueError):
                    advance(sequence,tick,weapon_handle=124,weapon='weapon_c4',seed='draw',
                        outgoing_disposition='dropped_outgoing'if dropped else'owned')
                self.assertEqual(sequence.clock.next_tick,tick)

    def test_deleted_departure_requires_an_existing_handle_and_an_actual_switch(self):
        sequence,profile=fixture()
        with self.assertRaisesRegex(ValueError,'observed exact-handle switch'):
            advance(sequence,seed='static_idle',outgoing_disposition='deleted_predecessor')
        sequence,profile=fixture()
        with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
            advance(sequence,seed='static_idle')
            with self.assertRaisesRegex(ValueError,'observed exact-handle switch'):
                advance(sequence,2,outgoing_disposition='deleted_predecessor')
            self.assertEqual(sequence.clock.next_tick,2)

    def test_a_new_knife_switch_does_not_discard_its_draw_in_favor_of_an_attack(self):
        sequence,_=fixture()
        with patch('tools.upgrader.source_weapon_timing_sequence_v1.compiled_kind',return_value='knife'):
            with self.assertRaisesRegex(ValueError,'coincides with an unqualified attack'):
                advance(sequence,weapon='weapon_knife',seed='draw',action='primary_miss')
        self.assertIsNone(sequence.clock)

    def test_knife_attack_seed_does_not_become_a_gun_or_unknown_knife_fallback(self):
        sequence,_=fixture()
        with self.assertRaisesRegex(ValueError,'Accepted knife attack'):
            advance(sequence,seed='knife_attack',action='primary_miss')
        sequence,_=fixture()
        with patch('tools.upgrader.source_weapon_timing_sequence_v1.compiled_kind',return_value='knife'):
            with self.assertRaisesRegex(ValueError,'explicit knife attack intent'):
                advance(sequence,weapon='weapon_knife',seed='knife_attack',action='fire')

    def test_checkpoint_is_read_only_and_a_source_seed_is_explicit(self):
        sequence,profile=fixture()
        with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
            first=advance(sequence,seed='static_idle')
            for _ in range(3):self.assertEqual(sequence.snapshot(tick=1,identity=(421,45,671)),first)
            self.assertEqual(sequence.clock.next_tick,2)
            advance(sequence,2)
        other,_=fixture()
        with self.assertRaises(ValueError):advance(other)

    def test_generation_mismatch_cannot_advance_or_silently_resume_a_clock(self):
        sequence,profile=fixture()
        with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
            advance(sequence,seed='static_idle')
            with self.assertRaises(ValueError):advance(sequence,2,identity=(421,45,672))
            self.assertEqual(sequence.clock.next_tick,2)
            with self.assertRaises(ValueError):advance(sequence,2)

    def test_gap_and_same_handle_item_change_do_not_reseed(self):
        for update in (dict(tick=3),dict(tick=2,weapon='weapon_glock'),dict(tick=2,seed='draw')):
            sequence,profile=fixture()
            with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
                advance(sequence,seed='static_idle')
                with self.assertRaises(ValueError):advance(sequence,**update)

    def test_shot_to_embedded_c4_remains_a_gap_instead_of_an_idle_substitute(self):
        sequence,profile=fixture()
        with patch('tools.upgrader.gun_timing_clock_v1.gun_action_profile',return_value=profile):
            advance(sequence,seed='static_idle');advance(sequence,2,action='fire')
            with self.assertRaisesRegex(ValueError,'Outgoing gun action/draw'):
                advance(sequence,3,weapon_handle=124,weapon='weapon_c4',seed='draw')
            with self.assertRaises(ValueError):sequence.snapshot(tick=2,identity=(421,45,671))


if __name__=='__main__':unittest.main()
