import unittest
from unittest.mock import Mock, patch

import numpy as np

from . import readonly_fixed_camera_lighting_2000948_v2 as lighting
from .owned_window_pixels_v1 import HEIGHT, WIDTH


TARGET = ['856.0', '-2390.0', '-297.0', '9.3', '167.4']
SETTLED = ['856.0', '-2389.9', '-297.0', '9.3', '167.4']
WITNESS = ['856.0', '-2389.9', '-361.0', '9.3', '147.4']


class FixedCameraLightingTests(unittest.TestCase):
    def test_enters_chase_and_witnesses_motion_before_the_final_placement(self):
        with patch.object(lighting, 'exchange') as exchange, patch.object(
                lighting, 'camera', side_effect=[WITNESS, SETTLED]):
            send, read = Mock(), Mock()
            result = lighting.place_camera(send, read, 'Player', TARGET)
        self.assertEqual(result['actual'], SETTLED)
        self.assertEqual(result['yaw_witness'], WITNESS)
        self.assertEqual([call.args[2] for call in exchange.call_args_list], [
            ['spec_goto 856.0 -2390.0 -297.0 9.3 147.4'],
            ['spec_player "Player"', 'spec_mode 2', 'spec_mode 3'],
            ['spec_goto 856.0 -2390.0 -297.0 9.3 167.4'],
        ])

    def test_refuses_missing_motion_witness(self):
        with patch.object(lighting, 'exchange') as exchange, patch.object(
                lighting, 'camera', return_value=TARGET):
            with self.assertRaisesRegex(ValueError, 'Camera move witness failed'):
                lighting.place_camera(Mock(), Mock(), 'Player', TARGET)
        exchange.assert_called_once()

    def test_requires_the_final_camera_to_settle(self):
        with patch.object(lighting, 'exchange'), patch.object(lighting, 'camera', return_value=WITNESS):
            with self.assertRaisesRegex(ValueError, 'Requested spectator camera did not settle'):
                lighting.place_camera(Mock(), Mock(), 'Player', TARGET)

    def test_detects_static_scene_registration_and_black_pixels(self):
        control = np.full((HEIGHT, WIDTH, 3), 64, dtype=np.uint8)
        control[110:140, 110:140] = 128
        trial = control.copy()
        trial[120:130, 120:130] = 0
        off = control // 2
        repeated = trial.copy()
        repeated[122, 122] = 128
        data = lighting.compare((trial, repeated, off, off, trial),
                                (control, control, off, off, control))
        self.assertEqual(data['candidate_only_black'], 99)
        self.assertEqual(data['genuine_only_black'], 0)
        self.assertGreater(data['structural_edges']['shared'], 0)
        self.assertLess(data['structural_edges']['overlap'], 1)
