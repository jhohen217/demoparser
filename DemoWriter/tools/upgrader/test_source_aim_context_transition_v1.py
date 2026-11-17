import unittest
from .source_aim_context_transition_v1 import AimContextTransition


class AimContextTransitionTests(unittest.TestCase):
    def test_native_startup_and_completed_context_blend(self):
        b=AimContextTransition(transition_seconds=.30000001192092896,
                               initial_context=dict(category=0,type=0))
        rows=[b.step(1/64,dict(category=2,type=0))for _ in range(40)]
        self.assertEqual([rows[i]['member90_raw8']for i in(0,1,18,19,20,26,33,39)],
                         [13,27,252,255,242,162,69,0])
        self.assertEqual(rows[18]['member95_raw3'],0)
        self.assertEqual(rows[19]['member95_raw3'],2)

    def test_native_interrupted_respawn_switch_captures_current_grip(self):
        b=AimContextTransition(transition_seconds=.30000001192092896,
                               initial_context=dict(category=1,type=13))
        for _ in range(4):b.step(1/64,dict(category=2,type=13))
        row=b.step(1/64,dict(category=1,type=13))
        self.assertEqual(row,dict(member90_raw8=13,member95_raw3=2,member96_raw5=13))

    def test_checkpoint_snapshot_and_invalid_update_preserve_state(self):
        b=AimContextTransition(transition_seconds=.3,initial_context=dict(category=3,type=13))
        b.step(1/64,dict(category=1,type=13));before=b.snapshot()
        changed=b.snapshot();changed['current']['type']=0
        self.assertEqual(b.snapshot(),before)
        for seconds,context in[(float('nan'),dict(category=1,type=13)),(1,dict(category=1,type=13)),
                                (1/64,dict(category=9,type=13))]:
            with self.assertRaises(ValueError):b.step(seconds,context)
            self.assertEqual(b.snapshot(),before)


if __name__=='__main__':unittest.main()
