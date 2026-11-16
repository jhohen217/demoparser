import unittest

from .native_render_clock_v1 import observer_script, require_stable_clock


class NativeRenderClockTests(unittest.TestCase):
    def setUp(self):
        self.clock = dict(curtime=514.36, demoTick=27218, localPawn=3404447772, mode=2, target=4621102)

    def test_stationary_local_camera_and_time_are_a_clock_pass_only(self):
        result = require_stable_clock(self.clock, dict(self.clock), 27218, 2, 4621102)
        self.assertTrue(result['renderer_clock_stable'])
        self.assertFalse(result['animation_phase_qualified'])

    def test_actual_advancing_converted_capture_is_rejected(self):
        before = dict(self.clock, curtime=514.4022216796875, demoTick=27220)
        after = dict(self.clock, curtime=514.5836791992188, demoTick=27232)
        with self.assertRaises(ValueError):
            require_stable_clock(before, after, 27218, 2, 4621102)

    def test_same_console_tick_does_not_mask_native_time_or_camera_drift(self):
        for change in (dict(curtime=514.37), dict(mode=3), dict(target=4621103), dict(localPawn=3404447773)):
            with self.assertRaises(ValueError):
                require_stable_clock(self.clock, dict(self.clock, **change), 27218, 2, 4621102)

    def test_read_only_script_uses_the_local_observer_not_any_recorded_observer(self):
        script = observer_script()
        self.assertIn('getEntityFromSplitScreenPlayer(0)', script)
        self.assertIn('c.getPlayerPawnHandle()', script)
        self.assertNotIn('getHighestEntityIndex', script)
        self.assertNotIn('mirv.exec', script)


if __name__ == '__main__':
    unittest.main()
