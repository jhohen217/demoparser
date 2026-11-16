import unittest

from .current_capture_2000939.capture_mp9_native_control_2000943_v1 import motion_actions


class SingleShotControlActionsTests(unittest.TestCase):
    def test_single_press_series_replaces_held_fire_and_keeps_one_normal_reload(self):
        actions=motion_actions(fire_settle_seconds=1,single_shots=24)
        self.assertEqual(sum(name.startswith('single_fire_') for name,*_ in actions),24)
        self.assertNotIn('fire',[a[0] for a in actions])
        self.assertEqual([a[0] for a in actions][-2:],['fire_settle','reload'])
        self.assertTrue(all(start==['+attack'] and stop==['-attack']
            for name,start,stop,_ in actions if name.startswith('single_fire_')))

    def test_default_control_is_unchanged_and_count_is_bounded(self):
        self.assertEqual([a[0] for a in motion_actions()][-2:],['fire','reload'])
        for count in (True,-1,33,1.0):
            with self.assertRaises(ValueError):motion_actions(single_shots=count)


if __name__=='__main__':unittest.main()
