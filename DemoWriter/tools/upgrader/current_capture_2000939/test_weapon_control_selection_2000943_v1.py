import unittest
from .capture_mp9_native_control_2000943_v1 import selected_weapons,motion_actions,movement_extent


class WeaponControlSelection(unittest.TestCase):
    def test_keeps_existing_default_and_accepts_source_weapon_names(self):
        self.assertEqual(selected_weapons(None), ['mp9', 'ak47'])
        self.assertEqual(selected_weapons(['awp', 'tec9', 'm4a1_silencer']),
                         ['awp', 'tec9', 'm4a1_silencer'])

    def test_rejects_commands_duplicates_and_unbounded_capture_sets(self):
        for values in [[], ['awp','awp'], ['awp;quit'], ['awp\nquit'], ['AWP'],
                       ['../awp'], ['a'*33], ['w'+str(i) for i in range(17)]]:
            with self.subTest(values=values):
                with self.assertRaisesRegex(ValueError, 'unique console weapon names'):
                    selected_weapons(values)

    def test_stance_cycles_keep_forward_held_through_duck_and_release_it(self):
        self.assertEqual(len(motion_actions()),8)
        pressed=set();enters=0
        for name,commands,stop,_ in motion_actions(True):
            for cmd in commands:
                if cmd.startswith('+'):pressed.add(cmd[1:])
                elif cmd.startswith('-'):pressed.discard(cmd[1:])
            if name.startswith('crouch_enter_'):
                enters+=1;self.assertEqual(pressed,{'forward','duck'})
            for cmd in stop:pressed.discard(cmd[1:])
        self.assertEqual(enters,3);self.assertFalse(pressed)

    def test_runway_applies_to_every_cycle_and_stationary_reads_are_not_motion(self):
        resets=[commands for name,commands,_,_ in motion_actions(True,(-1947,-965,-400,90))
                if name.startswith('transition_reset_')]
        self.assertEqual(len(resets),3)
        for commands in resets:self.assertIn('setang 0 90 0',commands)
        self.assertEqual(movement_extent([{'pawn_root':[1,2,3]}]*4),0)
        self.assertEqual(movement_extent([{'pawn_root':[1,2,3]},{'pawn_root':[2,2,3]},
                                          {'pawn_root':[4,6,3]}]),5)


if __name__=='__main__':
    unittest.main()
