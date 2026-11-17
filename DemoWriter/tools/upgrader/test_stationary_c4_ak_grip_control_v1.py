import math
import unittest
from unittest.mock import patch

from .stationary_c4_ak_grip_control_v1 import plan


class StationaryGripControlTests(unittest.TestCase):
    def test_only_normal_view_and_selection_inputs_without_attacks(self):
        p = plan(2, 'ak47', [0, -47.999954, .09681702, -37.642242])
        for row in p['rows']:
            command = row['command']
            self.assertNotIn(';', command)
            self.assertNotIn('\n', command)
            self.assertTrue(command.startswith('setang ') or command in ('slot1', 'slot3', 'slot5'))
            self.assertGreater(row['seconds'], 0)
        self.assertEqual(len({r['repeat'] for r in p['rows']}), 3)
        self.assertTrue(p['source_eye_and_body_yaw_verification_required'])

    def test_every_switch_has_one_uninterrupted_outgoing_hold_and_idle_incoming(self):
        p = plan(2, 'ak47', [0, -48, 0, -38], repeats=4)
        for repeat in range(4):
            rows = [r for r in p['rows'] if r['repeat'] == repeat]
            outgoing = next(i for i, r in enumerate(rows) if r['role'] == 'outgoing')
            self.assertEqual(rows[outgoing]['weapon'], 'c4')
            self.assertEqual(rows[outgoing]['seconds'] * 64, 492)
            self.assertEqual(rows[outgoing + 1]['weapon'], 'ak47')
            self.assertGreaterEqual(rows[outgoing + 1]['seconds'], 3)

    def test_rejects_unbounded_and_nonfinite_angles_before_commands(self):
        for values in ([math.nan, 0, 0, 0], [0, math.inf, 0, 0], [90, 0, 0, 0],
                       [0, 181, 0, 0], [0, 0, -90, 0], [0, 0, 0, -181],
                       [True, 0, 0, 0], ['0; quit', 0, 0, 0], [0, 0, 0]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                plan(2, 'ak47', values)

    def test_rejects_wrong_team_weapon_or_repeat_budget(self):
        for team, gun, repeats in ((3, 'ak47', 3), (2, 'awp', 3), (2, 'ak47', 1),
                                   (2, 'ak47', 5), (2, 'ak47', True)):
            with self.subTest(team=team, gun=gun, repeats=repeats), self.assertRaises(ValueError):
                plan(team, gun, [0, 0, 0, 0], repeats=repeats)

    def test_incomplete_or_conflicting_modes_never_reach_native_preflight(self):
        from .current_capture_2000939 import capture_mp9_native_control_2000943_v1 as control
        base=['capture','--out','D:/demoparser/.scratch/demo-upgrader/not-created-grip-negative-test',
              '--team','2','--weapons','ak47']
        for flags in (['--stationary-c4-ak-grip-control'],
                      ['--stationary-view-history','0','0','0','0'],
                      ['--stationary-c4-ak-grip-control','--draw-switch-control']):
            with self.subTest(flags=flags), patch('sys.argv',base+flags), \
                 patch.object(control,'fresh_directory'), \
                 patch.object(control,'weapon_controls',return_value={'weapons':[{'weapon':'ak47','gear_slot':'primary'}]}), \
                 patch.object(control.subprocess,'run') as preflight, patch.object(control.subprocess,'Popen') as launch:
                with self.assertRaises(ValueError):
                    control.main()
                preflight.assert_not_called()
                launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
