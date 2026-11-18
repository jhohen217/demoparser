from pathlib import Path
import unittest


class NormalStepHostTests(unittest.TestCase):
    def test_only_injected_preroll_callback_differs_from_frozen_stream_host(self):
        root=Path(__file__).parent;source=(root/'capture_readonly_pose_stream_2000946_v1.py').read_bytes()
        old=b'lifecycle_module=None,recording_validator=None):'
        self.assertEqual(source.count(old),1)
        expected=source.replace(old,b'lifecycle_module=None,recording_validator=None,preroll_runner=None):')
        old=b'from .observer_preroll_2000943_v1 import advance_followed,PrerollStartMismatch'
        self.assertEqual(expected.count(old),1)
        expected=expected.replace(old,b'from .observer_preroll_2000943_v1 import advance_followed as default_advance,PrerollStartMismatch\n                    advance_followed=preroll_runner or default_advance')
        self.assertEqual((root/'capture_readonly_pose_step_2000946_v1.py').read_bytes(),expected)


if __name__=='__main__':unittest.main()
