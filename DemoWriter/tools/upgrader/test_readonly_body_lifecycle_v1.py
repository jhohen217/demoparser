import unittest
from unittest.mock import Mock,patch
from .current_capture_2000939 import readonly_body_lifecycle_2000943_v1 as lifecycle
from .current_capture_2000939.capture_readonly_pose_2000943_v1 import main


class BodyLifecycleTests(unittest.TestCase):
    def test_factory_inspection_cannot_slow_a_running_lifecycle_window(self):
        with patch('subprocess.Popen')as launch,self.assertRaisesRegex(ValueError,'paused lifecycle'):
            main(['--out',r'D:\demoparser\.scratch\demo-upgrader\never-created-factory-test',
                '--body-lifecycle','--task-factory','--only-pawn','213','--skip-owner-inventory',
                '--exact-seek','--run-seconds','1'])
        launch.assert_not_called()

    def test_absent_source_generation_is_explicit_without_object_dereference(self):
        reader=Mock();reader.clock.return_value=dict(pointer=1,tick_candidate=10,time_candidate=1.)
        reader.source_generation_presence.return_value=dict(index=213,source_generation_present=False)
        with patch.object(lifecycle,'profiles',return_value=([],{},{})):
            value=lifecycle.snapshot(reader,213,(914<<14)|213)
        self.assertFalse(value['source_generation_present']);self.assertTrue(value['two_pass_equal'])
        reader.read_bytes.assert_not_called()

    def test_generation_changes_are_refused_even_when_both_generations_absent(self):
        reader=Mock();reader.clock.return_value=dict(pointer=1,tick_candidate=10,time_candidate=1.)
        reader.source_generation_presence.side_effect=[dict(index=213,source_generation_present=False,current_native_full_handle=1),
            dict(index=213,source_generation_present=False,current_native_full_handle=2)]
        with patch.object(lifecycle,'profiles',return_value=([],{},{})),self.assertRaisesRegex(ValueError,'paired reads'):
            lifecycle.snapshot(reader,213,(914<<14)|213)

    def test_lifecycle_cannot_bypass_living_pose_or_weapon_checks(self):
        for extra in (['--weapon-state'],['--follow-player','someone'],['--task-context']):
            with patch('subprocess.Popen')as launch,self.assertRaisesRegex(ValueError,'Lifecycle metadata'):
                main(['--out',r'D:\demoparser\.scratch\demo-upgrader\never-created-lifecycle-test',
                    '--body-lifecycle','--only-pawn','213','--exact-seek','--skip-owner-inventory',*extra])
            launch.assert_not_called()


if __name__=='__main__':unittest.main()
