import unittest

from .planned_weapon_control_2000946_v9 import valid_command


class RelativeAxisControlTests(unittest.TestCase):
    def test_only_bounded_single_relative_axis_commands_are_admitted(self):
        for command in ('yaw 0.25 1 1','yaw -0.5 1 1','yaw 0 1 1','yaw 128 1 1','yaw -128 1 1','+back','slot1'):
            self.assertTrue(valid_command(command),command)
        for command in ('yaw nan 1 1','yaw inf 1 1','yaw 128.01 1 1','yaw -128.01 1 1','yaw 1 1 1; quit','yaw 1 1 1\nquit',
                        'yaw 0.25','setang 0 1 0','cl_yawspeed 16'):
            self.assertFalse(valid_command(command),command)
