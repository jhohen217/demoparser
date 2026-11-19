import json
from pathlib import Path
import struct
import unittest

from .native_qangle_blend_2000946_v1 import quaternion
from .replay_scene_rotation_history_v1 import angles, quaternion_blend, replay


class SceneRotationReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.k = json.loads((Path(__file__).parent/'profiles/qangle_history_2000946_v4.json').read_text())['blend_constants']

    def scene(self):
        points = []
        for tick, yaw in [(101, 90), (100, 0)]:
            value = bytearray(96)
            struct.pack_into('<4f', value, 0x10, *quaternion([0, yaw, 0]))
            struct.pack_into('<I', value, 0x48, 0xffffffff)
            points.append(dict(tick=tick, seconds=tick/64, value_hex=value.hex()))
        return dict(mode=0, layout=dict(delay_seconds=1/64), entries=points)

    def argument(self, target):
        return dict(phase=0, requested_time=(target+1)/64, delay_bypass_argument=0)

    def test_halfway_shortest_rotation(self):
        r = replay(self.scene(), self.argument(100.5), self.k)
        self.assertEqual(r['endpoints'], [100, 101])
        self.assertAlmostEqual(r['predicted_angles'][1], 45, places=5)
        self.assertFalse(r['scene_setter_replayed'])

    def test_exact_endpoint_copies_native_quaternion(self):
        scene = self.scene()
        r = replay(scene, self.argument(101), self.k)
        self.assertEqual(r['predicted_hex'], scene['entries'][0]['value_hex'][32:64])

    def test_phase_mismatch_refuses_invented_time(self):
        argument = self.argument(100.5)
        argument['phase'] = 1
        with self.assertRaisesRegex(ValueError, 'Same observed'):
            replay(self.scene(), argument, self.k)

    def test_parent_and_epoch_transition_remain_unmodelled(self):
        scene = self.scene()
        value = bytearray.fromhex(scene['entries'][0]['value_hex'])
        value[0x54] = 1
        scene['entries'][0]['value_hex'] = value.hex()
        r = replay(scene, self.argument(100.5), self.k)
        self.assertEqual(r['classification'], 'parented_or_discontinuous_scene_rotation_unmodelled')

    def test_outside_ring_is_not_clamped(self):
        r = replay(self.scene(), self.argument(104), self.k)
        self.assertEqual(r['classification'], 'outside_scene_rotation_history')

    def test_sign_equivalent_endpoints_take_shortest_path(self):
        q = quaternion([0, 40, 0])
        result = quaternion_blend(q, [-v for v in q], .5, self.k)
        self.assertAlmostEqual(angles(result)[1], 40, places=5)


if __name__ == '__main__':
    unittest.main()
