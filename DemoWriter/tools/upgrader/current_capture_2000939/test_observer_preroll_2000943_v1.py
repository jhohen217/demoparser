import unittest
from .observer_preroll_2000943_v1 import advance_followed


class ObserverPrerollTests(unittest.TestCase):
    def run_case(self,*,before=None,after=None,start_clock=10,end_clock=18,label=10):
        initial=dict(mode=3,target_wire_handle=123,target_full_handle=456)
        observations=iter([initial if before is None else before,initial if after is None else after])
        clocks=iter([dict(normalized_tick_readonly_candidate=start_clock),dict(normalized_tick_readonly_candidate=start_clock),
                     dict(normalized_tick_readonly_candidate=end_clock)])
        replies=iter([f'Marked tick {label} in demo\n','seek finished at tick 18\n',''])
        self.commands=[]
        return advance_followed(lambda *args:self.commands.extend(args),lambda seconds:next(replies),
            lambda:next(observations),lambda:next(clocks),start=10,target=18,mode=3,wire=123,rate=1)

    def test_camera_is_witnessed_before_advancing_and_not_reselected_afterward(self):
        result=self.run_case()
        self.assertEqual(self.commands,['demo_marktick','demo_timescale 1','demo_goto 18 0 1','demo_pause'])
        self.assertEqual(result['target_label'],18)
        self.assertFalse(result['native_animation_phase_qualified'])

    def test_wrong_start_camera_or_clock_refuses_before_advancing(self):
        for args in(dict(before=dict(mode=2,target_wire_handle=123)),dict(start_clock=11),dict(label=11)):
            with self.subTest(args=args),self.assertRaises(ValueError):self.run_case(**args)
            self.assertFalse(any(x.startswith('demo_goto')for x in self.commands))

    def test_generation_change_or_wrong_ending_clock_cannot_become_a_pose(self):
        for args in(dict(after=dict(mode=3,target_wire_handle=123,target_full_handle=789)),dict(end_clock=19)):
            with self.subTest(args=args),self.assertRaises(ValueError):self.run_case(**args)


if __name__=='__main__':unittest.main()
