import math
import unittest
from unittest.mock import patch

from .stationary_c4_ak_grip_control_v1 import plan, verify_yaw_scale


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

    def test_orientation_snap_only_primes_body_before_eyes_only_request(self):
        p = plan(2, 'ak47', [0, -48, .1, -38], prime_exact=True)
        for repeat in range(3):
            rows = [r for r in p['rows'] if r['repeat'] == repeat]
            first = next(i for i, r in enumerate(rows) if r['role'] == 'view_prime')
            self.assertEqual(rows[first]['command'], 'setang_exact 0 -48 0')
            self.assertEqual(rows[first + 1]['command'], 'setang 0.1 -38 0')
            self.assertEqual(sum(r['command'].startswith('setang_exact ') for r in rows), 1)
        self.assertTrue(p['source_eye_and_body_yaw_verification_required'])

    def test_nonboolean_prime_flag_rejected(self):
        with self.assertRaises(ValueError):
            plan(2, 'ak47', [0, 0, 0, 0], prime_exact='yes')

    def test_mouse_yaw_preserves_pitch_and_uses_observed_scale_without_setting_it(self):
        p=plan(2,'ak47',[.1,-47.999954,.1,-37.642242],prime_exact=True,view_input='yaw',yaw_scale=.0154)
        rows=[r for r in p['rows']if r['role']=='view_final']
        self.assertEqual(len(rows),3)
        for r in rows:
            action,counts,start,end=r['command'].split()
            self.assertEqual((action,start,end),('yaw','1','1'))
            self.assertAlmostEqual(-float(counts)*.0154,10.357712,places=9)
        self.assertFalse(any(r['command'].startswith(('m_yaw','sensitivity'))for r in p['rows']))

    def test_mouse_input_rejects_pitch_changes_unknown_scale_and_unbounded_counts(self):
        for history,scale,prime in (([0,0,.1,0],.0154,True),([0,0,0,10],0,True),
                                     ([0,0,0,10],math.nan,True),([0,0,0,10],.00001,True),
                                     ([0,0,0,10],.0154,False)):
            with self.subTest(history=history,scale=scale,prime=prime),self.assertRaises(ValueError):
                plan(2,'ak47',history,prime_exact=prime,view_input='yaw',yaw_scale=scale)

    def test_native_scale_readback_refuses_duplicates_or_drift(self):
        target='tools.upgrader.current_capture_2000939.owned_frame_time_2000943_v1.exchange'
        for response in ('m_yaw = 0.022\nsensitivity = 0.8\n',
                         'm_yaw = 0.022\nsensitivity = 0.7\nsensitivity = 0.7\n',
                         'm_yaw = NaN\nsensitivity = 0.7\n'):
            with self.subTest(response=response),patch(target,return_value=response),self.assertRaises(ValueError):
                verify_yaw_scale(None,None,.0154)
        with patch(target,return_value='m_yaw = 0.022 ()\nsensitivity = 0.7 (default 1.25)\n'):
            self.assertAlmostEqual(verify_yaw_scale(None,None,.0154)['actual_scale'],.0154)

    def test_incomplete_or_conflicting_modes_never_reach_native_preflight(self):
        from .current_capture_2000939 import capture_mp9_native_control_2000943_v1 as control
        base=['capture','--out','D:/demoparser/.scratch/demo-upgrader/not-created-grip-negative-test',
              '--team','2','--weapons','ak47']
        for flags in (['--stationary-c4-ak-grip-control'],
                      ['--stationary-view-history','0','0','0','0'],
                      ['--stationary-prime-exact'],
                      ['--stationary-view-input','yaw','--stationary-yaw-scale','.0154'],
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
