import json
import ast
from pathlib import Path
import struct
import unittest

from .native_qangle_blend_2000946_v1 import blend as old_blend
from .native_qangle_blend_2000947_v1 import blend
from .replay_scene_rotation_history_v1 import quaternion_blend as old_quaternion_blend
from .replay_scene_rotation_history_v3 import quaternion_blend
from .port.prepare_history_audits_2000947_v1 import substitute


class CurrentHistoryMathTests(unittest.TestCase):
    def constants(self):
        root = Path(__file__).parent/'profiles'
        return [json.loads((root/('qangle_history_'+build+'_v4.json')).read_text(encoding='utf8'))['blend_constants']
                for build in ('2000946','2000947')]

    def test_module_substitution_is_simultaneous_and_identifier_exact(self):
        self.assertEqual(substitute('a_v1 a_v2 a_v10',{'a_v1':'a_v2','a_v2':'a_v3'}), 'a_v2 a_v3 a_v10')

    def test_relocated_euler_coefficients_preserve_float32_outputs(self):
        a,b = self.constants()
        for old,new in (([0,0,0],[12,70,0]),([-60,179,0],[40,-178,0]),([0,90,0],[0,-90,0])):
            for fraction in (0,.125,.5,.875,1):
                expected,actual=old_blend(old,new,fraction,a),blend(old,new,fraction,b)
                self.assertEqual(struct.pack('<3f',*expected),struct.pack('<3f',*actual))

    def test_relocated_quaternion_coefficients_preserve_float32_outputs(self):
        a,b = self.constants()
        for fraction in (.125,.5,.875):
            old,new=[0,0,0,1],[0,0,.70710677,.70710677]
            self.assertEqual(struct.pack('<4f',*old_quaternion_blend(old,new,fraction,a)),
                             struct.pack('<4f',*quaternion_blend(old,new,fraction,b)))

    def test_old_instruction_key_dictionary_is_not_silently_accepted(self):
        old,_=self.constants()
        with self.assertRaises(KeyError):
            blend([0,0,0],[10,90,0],.5,old)

    def test_body_replay_changes_only_the_bound_profile_identity(self):
        root=Path(__file__).parent
        old=(root/'replay_body_pose_history_v1.py').read_text(encoding='utf8')
        new=(root/'replay_body_pose_history_2000947_v1.py').read_text(encoding='utf8')
        profile=json.loads((root/'profiles/body_pose_history_2000947_v2.json').read_text(encoding='utf8'))
        from .current_capture_2000938 import destination_dockcase_v1 as io
        expected=old.replace('3E8FACA3C6070F9DD8586602D0831B0E09B860A13CC0EF09301C71BB68951CC5',
                             io.pin(root/'profiles/body_pose_history_2000947_v2.json')['sha256'])
        self.assertEqual(ast.dump(ast.parse(expected)),ast.dump(ast.parse(new)))


if __name__ == '__main__':
    unittest.main()
