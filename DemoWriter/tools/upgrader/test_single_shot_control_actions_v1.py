import unittest

from .current_capture_2000939.capture_mp9_native_control_2000943_v1 import motion_actions,grenade_actions


class SingleShotControlActionsTests(unittest.TestCase):
    def test_grenade_pins_hold_until_explicit_release_and_do_not_attempt_reload(self):
        actions=grenade_actions('hegrenade');rows={name:(start,stop,duration) for name,start,stop,duration in actions}
        self.assertEqual(rows['strong_pin'][:2],(['+attack'],[]))
        self.assertEqual(rows['soft_pin'][:2],(['+attack2'],[]))
        self.assertEqual(rows['lob_pin'][:2],(['+attack','+attack2'],[]))
        self.assertEqual(rows['strong_release'][0],['-attack','-attack2'])
        self.assertNotIn('reload',rows)
        self.assertEqual(sum(name.endswith('_draw') for name in rows),3)

    def test_long_idle_control_does_not_add_another_attack_or_reload(self):
        actions=motion_actions(single_shots=1,melee=True,knife_idle_seconds=20)
        self.assertEqual(actions[-1],('knife_idle',[],[],20))
        self.assertEqual(sum(a[0].startswith('single_fire_') for a in actions),1)
        self.assertNotIn('reload',[a[0] for a in actions])
        with self.assertRaises(ValueError):motion_actions(knife_idle_seconds=31)

    def test_melee_controls_collect_both_attack_modes_without_an_impossible_reload(self):
        actions=motion_actions(single_shots=6,secondary_shots=4,melee=True,fire_settle_seconds=1)
        self.assertNotIn('reload',[a[0] for a in actions])
        self.assertEqual(sum(a[0].startswith('secondary_fire_') for a in actions),4)
        self.assertEqual(actions[-1][0],'fire_settle')
        self.assertTrue(all(a[1:3]==(['+attack2'],['-attack2']) for a in actions if a[0].startswith('secondary_fire_')))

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
