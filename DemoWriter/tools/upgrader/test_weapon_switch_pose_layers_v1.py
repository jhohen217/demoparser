import unittest

from .compose_r19_ssg08_rapid_switch_v1 import timed_aim
from .weapon_switch_pose_layers_v1 import (
    HE_DRAW, HE_IDLE, KNIFE_DRAW, KNIFE_IDLE, RIFLE_DRAW, RIFLE_IDLE, RIFLE_SHOT,
    Blend, Clip, blend_payload, transition_layers,
)


def samplers(node):
    if isinstance(node, Blend):
        return samplers(node.left) + samplers(node.right)
    return [(node.resource, node.phase)] if isinstance(node, Clip) else []


class WeaponSwitchPoseLayersTests(unittest.TestCase):
    def layer(self, age, *, rifle_offset=4):
        return transition_layers(105+age, shot=100, knife=105, rifle=105+rifle_offset, he=121,
                                 shot_seconds=1.666700005531311)

    def test_early_rifle_return_does_not_reset_knife_draw_or_recoil(self):
        expected = [(RIFLE_IDLE,0), (KNIFE_IDLE,0), (KNIFE_DRAW,5120), (RIFLE_SHOT,6144)]
        self.assertEqual(samplers(self.layer(4)), expected)
        self.assertEqual(self.layer(4), self.layer(4,rifle_offset=5))
        self.assertIn((RIFLE_DRAW,1024), samplers(self.layer(6)))
        self.assertIn((KNIFE_DRAW,7168), samplers(self.layer(6)))
        self.assertEqual(samplers(self.layer(12)), [(KNIFE_IDLE,0), (RIFLE_IDLE,0), (RIFLE_DRAW,7168)])

    def test_he_draw_preserves_the_outgoing_rifle_then_expires_all_prior_layers(self):
        entering = samplers(self.layer(16))
        self.assertEqual(entering[-3:], [(RIFLE_DRAW,11264), (HE_DRAW,1024), (HE_DRAW,1024)])
        self.assertEqual(self.layer(16).left.mask_fades, (100,20))
        self.assertEqual(samplers(self.layer(28)), [(HE_IDLE,0), (HE_DRAW,13312)])

    def test_nested_mask_references_the_inner_blend_result(self):
        fields = {name:(value,width) for name,value,width in blend_payload(255,(100,20),5)}
        self.assertEqual(fields["mask.count"],(5,5))
        self.assertEqual(fields["mask.op4.operand0"],(2,3))
        self.assertEqual(fields["mask.op4.operand1"],(3,3))
        self.assertEqual(fields["mask.op4.weight_raw8"],(20,8))

    def test_aim_follows_the_original_equip_before_the_draw_starts(self):
        fields = timed_aim(109,105,109,121,19)
        self.assertEqual((fields["aim.member97.raw3"], fields["aim.member95.raw3"],
                          fields["aim.member90.raw8"]), (3,1,13))
        self.assertEqual(timed_aim(120,105,109,121,183)["aim.member80.raw8"],43)


if __name__ == "__main__":
    unittest.main()
