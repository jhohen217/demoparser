import unittest
import copy
from pathlib import Path

from .capture_equivalence_2000946_v1 import verify_sources, OLD_BOUND, NEW_BOUND, sources, same_capture
from .current_capture_2000938 import destination_dockcase_v1 as io


class CaptureInputBoundaryTests(unittest.TestCase):
    def test_actual_sources_differ_only_in_control_tick_admission(self):
        self.assertEqual(len(sources()), 4)

    def test_measurement_or_unconditional_bound_change_is_refused(self):
        old = ('start\n'+OLD_BOUND+'\nobserve_original_pose()\n').encode()
        new = old.replace(OLD_BOUND.encode(), NEW_BOUND.encode())
        wrapper = b'import capture_readonly_pose_step_2000946_v3\n'
        changed_wrapper = wrapper.replace(b'_v3', b'_v4')
        verify_sources(old, new, wrapper, changed_wrapper)
        for invalid in (new.replace(b'observe_original_pose', b'change_pose'),
                        new.replace(b'(8192 if args.control_recording else 6500)', b'8192')):
            with self.assertRaises(ValueError):
                verify_sources(old, invalid, wrapper, changed_wrapper)

    def test_equivalence_keeps_runtime_and_observation_controls_strict(self):
        root = Path(__file__).parent/'current_capture_2000939'
        before = dict(producer=io.pin(root/'capture_readonly_pose_step_2000946_v3.py'),
                      reader=io.pin(root/'capture_readonly_pose_2000946_v10.py'),
                      runtime='same-runtime', running_metrics=True, requested_observer_modes=[3],
                      fast_mode=True, fps_limit=30, run_sample_limit=1500)
        before['adapter_sources'] = [before['reader']]
        after = copy.deepcopy(before)
        after.update(producer=io.pin(root/'capture_readonly_pose_step_2000946_v4.py'),
                     reader=io.pin(root/'capture_readonly_pose_2000946_v11.py'))
        after['adapter_sources'] = [after['reader']]
        original = copy.deepcopy(after)
        same_capture(before, after)
        self.assertEqual(after, original)
        for key, value in [('fps_limit', 60), ('runtime', 'other-runtime'), ('run_sample_limit', 6000)]:
            invalid = dict(after, **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                same_capture(before, invalid)
