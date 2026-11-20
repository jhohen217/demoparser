from copy import deepcopy
import unittest

from .legacy_aug_timing_v1 import AUGTimingClock, WEAPON, scope_mode, shot_branches
from .source_fire_clip_selection_v1 import select_source_fire_clip
from .test_gun_timing_clock_v1 import cursor
from .test_source_fire_clip_selection_v1 import selector_fixture


class LegacyAUGTimingTests(unittest.TestCase):
    def test_shot_selection_preserves_the_compiled_graph_and_ammo_branches(self):
        graph, clips = selector_fixture()
        graph['m_resources'].append('scoped.vnmclip')
        clips['scoped.vnmclip'] = dict(clips['normal.vnmclip'], m_flDuration=.3)
        for path, node in zip(graph['m_nodePaths'], graph['m_nodes']):
            if path.endswith('/ShootIronsight'):
                node['m_nDataSlotIdx'] = 2
        original = deepcopy(graph)
        normal, scoped = shot_branches(graph, clips, 30)
        self.assertEqual(graph, original)
        self.assertEqual(scoped[0], 'scoped.vnmclip')
        self.assertEqual(select_source_fire_clip(normal, clips, weapon=WEAPON, ammo_after_shot=0)[0],
                         'empty.vnmclip')

    def test_source_zoom_uses_typed_agreeing_fields(self):
        self.assertTrue(scope_mode({'m_bIsScoped':True}, {'m_zoomLevel':1}))
        self.assertFalse(scope_mode({'m_bIsScoped':False}, {'m_zoomLevel':0}))
        for scoped, zoom in ((False,1), (True,0), (1,1), (True,True), (True,2)):
            with self.subTest(scoped=scoped,zoom=zoom), self.assertRaisesRegex(ValueError, 'must agree'):
                scope_mode({'m_bIsScoped':scoped}, {'m_zoomLevel':zoom})

    def test_fire_requires_the_measured_scoped_age_and_keeps_scoped_state(self):
        clock = cursor()
        clock.__class__ = AUGTimingClock
        clock.scoped = False
        clock.scope_start = None
        clock.scoped_clip = 'scoped.vnmclip', clock.profile['shoot']
        clock.profile['resources'] = {'shoot':'normal.vnmclip'}
        edge = clock.next_tick
        with self.assertRaisesRegex(ValueError, 'accepted source edge'):
            clock.advance(edge, scoped=True)
        clock.advance(edge, scoped=True, scope_input=True)
        for tick in range(edge+1, edge+26):
            clock.advance(tick)
        with self.assertRaisesRegex(ValueError, 'measured scoped shot age'):
            clock.advance(edge+26, action='fire', ammo_after_shot=29, scoped=True)
        clock.advance(edge+26)
        self.assertEqual(clock.advance(edge+27, action='fire', ammo_after_shot=29)['gameplay_state'], 101)
        self.assertEqual(clock.advance(edge+28)['gameplay_state'], 101)


if __name__ == '__main__':
    unittest.main()
