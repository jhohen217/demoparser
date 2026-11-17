import unittest
from .source_aim_overlay_values_v1 import AimOverlayValues
from .source_aim_values_v1 import Blend


def model():
    return AimOverlayValues(hand_ik_seconds=.30000001192092896,action_seconds=.4000000059604645,
        transition_seconds=.30000001192092896,recovery_in_seconds=.3499999940395355,
        recovery_out_seconds=.10000000149011612,initial_context=dict(category=3,type=13),
        initial_hand_enabled=True,initial_action_active=False,initial_recovery_active=True)


class AimOverlayTests(unittest.TestCase):
    def test_native_recovery_falls_on_rifle_to_knife_switch(self):
        b=model();rows=[b.step(1/64,dict(category=1,type=13),hand_enabled=False,
                              action_active=True,action_ending=False)for _ in range(7)]
        self.assertEqual([r['member8c.raw8']for r in rows],[215,175,135,96,56,16,0])
        self.assertEqual(rows[0]['member90.raw8'],13)

    def test_native_duration_change_preserves_progress_before_reversal(self):
        b=Blend(.35,False);b.update(.175,True);before=b.weight()
        b.set_duration(.1);self.assertAlmostEqual(b.weight(),before,places=6)
        b.update(0,False);self.assertAlmostEqual(b.weight(),before,places=6)
        self.assertAlmostEqual(b.update(.05,False),0,places=6)

    def test_invalid_input_is_atomic_and_checkpoint_snapshot_is_detached(self):
        b=model();before=b.snapshot();copy=b.snapshot();copy['grip']['current']['type']=0
        self.assertEqual(b.snapshot(),before)
        for context,flag in[(dict(category=8,type=13),True),(dict(category=3,type=13),1)]:
            with self.assertRaises(ValueError):
                b.step(1/64,context,hand_enabled=flag,action_active=False,action_ending=False)
            self.assertEqual(b.snapshot(),before)


if __name__=='__main__':unittest.main()
