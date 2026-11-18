import unittest
from unittest.mock import Mock, patch

from . import readonly_body_lifecycle_2000945_v1 as lifecycle
from .capture_readonly_pose_2000945_v1 import main


class CurrentBodyLifecycleTests(unittest.TestCase):
    def reader(self):
        reader = Mock()
        reader.clock.return_value = dict(pointer=1, tick_candidate=10, time_candidate=1.)
        return reader

    def test_absent_source_generation_requires_no_object_read(self):
        reader = self.reader()
        reader.source_generation_presence.return_value = dict(index=213, source_generation_present=False)
        with patch.object(lifecycle, 'profiles', return_value=([], {}, {})):
            value = lifecycle.snapshot(reader, 213, (914 << 14) | 213)
        self.assertFalse(value['source_generation_present'])
        self.assertTrue(value['two_pass_equal'])
        reader.read_bytes.assert_not_called()

    def test_generation_change_is_refused_even_when_both_reads_are_absent(self):
        reader = self.reader()
        reader.source_generation_presence.side_effect = [
            dict(source_generation_present=False, current_native_full_handle=1),
            dict(source_generation_present=False, current_native_full_handle=2)]
        with patch.object(lifecycle, 'profiles', return_value=([], {}, {})), \
                self.assertRaisesRegex(ValueError, 'paired reads'):
            lifecycle.snapshot(reader, 213, (914 << 14) | 213)

    def test_factory_inspection_refuses_before_loading_any_profile(self):
        with patch.object(lifecycle, 'profiles') as profiles, \
                self.assertRaisesRegex(ValueError, 'factory inspection is not ported'):
            lifecycle.snapshot(self.reader(), 213, (914 << 14) | 213, read_factory=True)
        profiles.assert_not_called()

    def test_metadata_mode_cannot_bypass_living_pose_checks(self):
        for extra in (['--follow-player', 'someone'], ['--task-context']):
            with patch('subprocess.Popen') as launch, self.assertRaisesRegex(ValueError, 'Lifecycle metadata'):
                main(['--out', r'D:\demoparser\.scratch\demo-upgrader\never-created-current-lifecycle-test',
                      '--body-lifecycle', '--only-pawn', '213', '--exact-seek',
                      '--skip-owner-inventory', *extra])
            launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
