from fractions import Fraction
import unittest

from .animtask_context_codec_2000943_v1 import decode
from .build_r22_airborne_jump_clock_probe_v1 import clock_rate, shifted_recipe
from .test_animtask_context_codec_2000943_v1 import OLD


class AirborneJumpClockTests(unittest.TestCase):
    def test_stock_clock_must_advance_from_takeoff_without_restart(self):
        trace = [1707, 3413, 5120, 6827, 8533, 10240, 11947, 13653]
        self.assertEqual(clock_rate([trace, trace.copy()]), Fraction(5120, 3))
        reset = [*trace[:6], 1707, 3413]
        with self.assertRaisesRegex(ValueError, 'advance from zero'):
            clock_rate([reset, reset.copy()])

    def test_weapon_and_crouch_clocks_share_the_existing_standing_clock(self):
        topology = bytes.fromhex('5543382084234608a718444e50288570160be1b8771a442a3a5926')
        payload = bytes.fromhex(
            'f62d02009c044095160045a5be00a862450200a00600b0e87f00548efcbf3e007'
            'eb1aa9978d580c2d2ab2edeae1a5058f4090090e7f01fe05f6720'
        )
        stream = decode(topology, payload, OLD)['payload']
        fields = {cell['name']: cell for cell in stream['fields']}
        clips = {
            11: 'jump_additive_start', 12: 'jump_additive_start_rifle',
            14: 'jump_additive_crouch_start', 15: 'jump_additive_crouch_start_rifle',
        }
        edited, changes = shifted_recipe(
            (topology, payload, stream, fields), clips, OLD, 8, Fraction(5120, 3),
        )
        self.assertEqual({change['name']: change['after'] for change in changes},
                         {f'task{i}.sample.normalized_time_raw16': 13654 for i in (12, 14, 15)})
        updated = decode(topology, edited, OLD)['payload']
        expected = {name: cell['raw'] for name, cell in fields.items()}
        expected.update({change['name']: change['after'] for change in changes})
        self.assertEqual({cell['name']: cell['raw'] for cell in updated['fields']}, expected)
        self.assertEqual(updated['opaque_tail_raw'], stream['opaque_tail_raw'])
