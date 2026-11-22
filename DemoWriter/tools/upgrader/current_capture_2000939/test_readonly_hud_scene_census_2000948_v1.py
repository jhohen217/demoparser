import unittest

from .readonly_hud_pose_2000948_v1 import LINKS
from .readonly_hud_scene_census_2000948_v1 import hud_candidates


def scene(key, parent, handle, kind, *, dormant=False):
    return dict(scene=key, parent_scene=parent, owner_entity=key*10, dormant=dormant,
                model_name='p2000' if kind == LINKS['hud_weapon'][3] else None,
                owner_identity=dict(full_handle=handle, rtti=dict(type_name=kind)))


class HudCensusTests(unittest.TestCase):
    def test_two_same_model_scenes_have_distinct_parents_and_generations(self):
        arms = scene(30, 10, 300, LINKS['hud_arms'][3])
        held = scene(40, 20, 400, LINKS['hud_weapon'][3])
        drawn = scene(50, 30, 500, LINKS['hud_weapon'][3])
        other_gun = scene(60, 10, 600, 'P2000', dormant=True)
        outgoing = scene(70, 60, 700, LINKS['hud_weapon'][3])
        scenes = dict(index=8, pawn={'scene': 10}, weapon={'scene': 20}, pawn_full_handle=100,
                      active_weapon_full_handle=200, pawn_children=[arms, held, other_gun, outgoing],
                      weapon_children=[held])
        inventory = dict(rows=[dict(arms, pawn_index=8, hud_scene_children=[drawn]),
                               dict(other_gun, pawn_index=8, owner_full_handle=100)])
        by_handle = {row['full_handle']: row for row in hud_candidates(scenes, inventory, 300)}
        self.assertEqual(set(by_handle), {300, 400, 500, 700})
        self.assertEqual(by_handle[300]['parent_role'], 'pawn')
        self.assertEqual(by_handle[400]['parent_role'], 'held_weapon')
        self.assertEqual(by_handle[500]['parent_role'], 'linked_arms')
        self.assertEqual(by_handle[700]['parent_role'], 'other_owned_entity')
        self.assertEqual(by_handle[700]['parent_full_handle'], 600)
        self.assertTrue(by_handle[700]['parent_dormant'])
        self.assertFalse(by_handle[700]['dormant'])
