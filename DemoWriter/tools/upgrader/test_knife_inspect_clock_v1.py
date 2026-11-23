import unittest
from unittest.mock import patch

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

    def test_primary_keeps_one_last_inspect_child(self):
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
        cancel = decode(clock.cancel_into_primary(38, primary))['root']
        weapon = cancel['children'][0]['node']
        self.assertEqual((weapon['a'], weapon['b']), (reset, incoming))
        outgoing, = weapon['children']
        self.assertEqual(outgoing['key'], 112)
        self.assertEqual(outgoing['node']['a'], inspect['node']['b'])
        self.assertEqual(outgoing['node']['b']['fraction_u16'], 1499)
        with self.assertRaises(ValueError):
            clock.advance(39)
