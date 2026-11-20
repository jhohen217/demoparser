import unittest

from .audit_independent_action_state_v1 import pick_actions


def fire(tick, handle, weapon='weapon_awp'):
    return dict(tick=tick, name='weapon_fire', keys={'weapon': weapon, 'userid_pawn': handle})


class IndependentActionSelectionTests(unittest.TestCase):
    def test_selects_three_per_weapon_and_keeps_signed_generation(self):
        handle = 0xC0000032
        events = [fire(tick, handle-(1 << 32)) for tick in range(2, 7)]
        events.append(fire(5, 0x10003, 'weapon_ak47'))
        actions, excluded = pick_actions(events, set(range(8)))
        self.assertEqual([r['tick'] for r in actions if r['weapon'] == 'weapon_awp'], [2, 4, 6])
        self.assertEqual((actions[0]['pawn'], actions[0]['serial']), (50, (handle >> 15) & 1023))
        self.assertEqual(len(actions), 4)
        self.assertEqual(excluded, {})

    def test_excludes_missing_handles_and_incomplete_packet_windows(self):
        events = [fire(3, -1), fire(6, 0x10003), fire(9, 0x10003)]
        actions, excluded = pick_actions(events, {2, 3, 4, 6, 7, 8, 9, 10})
        self.assertEqual([row['tick'] for row in actions], [9])
        self.assertEqual(excluded, {'missing_pawn_handle': 1, 'missing_adjacent_packet': 1})
