import copy
import json
from pathlib import Path
import unittest

from .planned_weapon_control_2000947_v9 import validate, valid_command
from ..current_capture_2000938 import destination_dockcase_v1 as io


class CurrentGenuineRecorderTests(unittest.TestCase):
    def plan(self):
        value=json.loads((io.SCRATCH/'relative-aim-independent-source-2000946-v1.plan.json').read_text(encoding='utf8'))
        value['schema']='planned-genuine-weapon-control.2000947.v1'
        return value

    def test_original_relative_input_schedule_is_supported(self):
        plan=self.plan()
        self.assertEqual(validate(plan),plan)

    def test_non_input_commands_are_refused(self):
        self.assertFalse(valid_command('quit'))
        plan=self.plan();plan['cases'][0]['actions'][0]['commands']=['quit']
        with self.assertRaises(ValueError):validate(plan)

    def test_timed_absolute_sweep_is_still_refused(self):
        plan=self.plan();plan['cases'][0]['view']['yaw_amplitude']=1
        with self.assertRaises(ValueError):validate(plan)


if __name__=='__main__':
    unittest.main()
