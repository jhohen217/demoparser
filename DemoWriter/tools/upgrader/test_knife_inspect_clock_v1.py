import unittest
from unittest.mock import patch

from .build_r22_draw_inspect_v1 import choose_ct_episodes, choose_episodes, release_sequence
from .build_viewmodel_draw_timing_v1 import fraction_time, pack_tree
from .knife_inspect_clock_v1 import KnifeInspectClock, inspect_time, timing_node
from .network_anim_timing_v1 import decode


class KnifeInspectClockTests(unittest.TestCase):
    def test_event_fraction_is_local_to_the_selected_segment(self):
        events = ((0.0, 0.25), (0.25, 0.5), (0.75, 0.25))
        self.assertEqual(inspect_time(events, 0.5), dict(fraction_time(0.5), code_u8=1))
        self.assertEqual(inspect_time(events, 0.75), dict(fraction_time(0), code_u8=2))
        with self.assertRaises(ValueError):
            inspect_time(events, 1.0)

    def test_attack_keeps_one_last_inspect_child(self):
        profile = dict(weapon_key=89, inspect_key=112, source_seconds=1.166700005531311,
                       inspect_seconds=6.199999809265137, blend_seconds=0.6499999761581421,
                       segments=((0.0, 0.22043010592460632), (0.22043010592460632, 0.5860215425491333),
                                 (0.8064516186714172, 0.19354838132858276)))
        with patch('tools.upgrader.knife_inspect_clock_v1.inspect_profile', return_value=profile):
            clock = KnifeInspectClock(None, first_tick=37, prior_phase='secondary_miss', interval=1 / 64)
        opening = decode(clock.advance(37))['root']
        inspect = opening['children'][0]['node']['children'][0]
        self.assertEqual((inspect['key'], inspect['node']['b']['fraction_u16']), (112, 749))
        reset = fraction_time(0)
        incoming = fraction_time(0.02)
        primary = pack_tree(timing_node(incoming, incoming, [
            dict(key=89, node=timing_node(reset, incoming))
        ]))
        cancel = decode(clock.cancel_into_attack(38, primary))['root']
        weapon = cancel['children'][0]['node']
        self.assertEqual((weapon['a'], weapon['b']), (reset, incoming))
        outgoing, = weapon['children']
        self.assertEqual(outgoing['key'], 112)
        self.assertEqual(outgoing['node']['a'], inspect['node']['b'])
        self.assertEqual(outgoing['node']['b']['fraction_u16'], 1499)
        with self.assertRaises(ValueError):
            clock.advance(39)

    def test_repeated_press_during_one_draw_keeps_the_first_clock(self):
        first = dict(item=59, pawn=17, held=250, equip=200, press=212, release=219,
                     age=12, next_observed_boundary=281, boundary_kind='primary_miss',
                     dense_original_net_ticks=True)
        second = dict(first, press=243, release=250, age=43)
        long = dict(first, equip=300, press=312, release=319, next_observed_boundary=700)
        accepted, pending = choose_episodes([first, second, long], 800)
        self.assertEqual([(row['press'], row['repeat_presses']) for row in accepted], [(212, [243])])
        self.assertEqual([row['press'] for row in pending], [312])

    def test_second_inspect_requires_four_edges_from_the_same_held_knife(self):
        edges = [dict(label=tick, held=held, changed=True, handle=250, candidate_command_byte_exact=True)
                 for tick, held in ((1567, True), (1576, False), (2396, True), (2404, False))]
        episode = dict(press=1567, release=1576, held=250, edges=edges, next_observed_boundary=2434,
                       boundary_kind='weapon_switch')
        self.assertEqual(release_sequence(episode), (1576, 2396))
        edges[2]['handle'] = 251
        with self.assertRaises(ValueError):
            release_sequence(episode)

    def test_ct_plan_preserves_an_early_repeat_but_refuses_an_unmeasured_late_press(self):
        edges = [dict(label=tick, held=held, changed=True, handle=250, candidate_command_byte_exact=True)
                 for tick, held in ((2350, True), (2361, False), (2368, True), (2376, False))]
        row = dict(item=42, press=2350, release=2361, age=42, held=250, edges=edges,
                   next_observed_boundary=3036, boundary_kind='weapon_switch',
                   incoming_item=44, dense_original_net_ticks=True)
        episode, = choose_ct_episodes([row])
        self.assertEqual(episode['repeat_presses'], [2368])
        edges[2]['label'] = 2700
        edges[3]['label'] = 2708
        with self.assertRaises(ValueError):
            choose_ct_episodes([row])
