import struct
import unittest
from unittest.mock import patch

from .readonly_control_trace_2000946_v1 import snapshot


class ControlTraceTests(unittest.TestCase):
    def observe(self, change_generation=False):
        class Observer:
            calls = 0
            def clock(self):
                return dict(pointer=1, frame_candidate=12, tick_candidate=20, time_candidate=.5)
            def bound_actor(self, index, wire):
                self.calls += 1
                return dict(pawn_entity=100, weapon_entity=200,
                            active_weapon_wire_handle=2 if change_generation and self.calls > 1 else 1)
            def actor_once(self, *args):
                raise AssertionError('Timed control trace must not read pose metadata')
            fast_actor = actor_once
        pointers = {100+0x330: 1000, 200+0x330: 2000, 1000+0x30: 100,
                    2000+0x30: 200, 1000+0x1e8: 3003, 2000+0x1e8: 4005}
        module = 'tools.upgrader.current_capture_2000939.readonly_control_trace_2000946_v1.'
        def object_pointer(observer, address):
            value = pointers[address]
            if address in (1000+0x1e8, 2000+0x1e8):
                raise AssertionError('A string is not an aligned object pointer')
            return value
        with patch(module+'pointer', side_effect=object_pointer), \
             patch(module+'number', side_effect=lambda observer, address, kind: pointers[address]), \
             patch(module+'read', return_value=struct.pack('<3f', 1, 2, 3)), \
             patch(module+'string', side_effect=lambda observer, address: 'pawn.vmdl' if address == 3003 else 'weapon.vmdl'):
            return snapshot(Observer(), dict(pawn_index=421, pawn_wire_handle=123))

    def test_identity_and_position_without_pose_reads(self):
        result = self.observe()
        self.assertEqual(result['pawn']['scene_origin'], [1, 2, 3])
        self.assertEqual(result['weapon']['model_name'], 'weapon.vmdl')

    def test_switch_during_trace_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'generation/frame'):
            self.observe(change_generation=True)


if __name__ == '__main__':
    unittest.main()
