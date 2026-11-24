import struct
import unittest

from .apply_current_plant_deadlines_v1 import COMPLETION_CLOCK, USE, completion_lead
from .build_legacy_weapon_selection_diagnostic_v1 import ATTACK, SELECT, SUBTICK_MOVE, wire


LEFT = 1 << 9


def varint(tag, value):
    return wire.encvar(tag << 3) + wire.encvar(value)


def message(tag, data):
    return wire.encvar(tag << 3 | 2) + wire.encvar(len(data)) + data


def base(buttons, changed=0, subtick=b''):
    return message(3, varint(1, buttons) + varint(2, changed)) + subtick


def step(button, pressed=1, when=.4375):
    return message(SUBTICK_MOVE, varint(1, button) + varint(2, pressed) +
                   wire.encvar(3 << 3 | 5) + struct.pack('<f', when))


class CompletionClockTests(unittest.TestCase):
    def test_use_and_changing_lead_accept_the_final_original_clock(self):
        clocks = [(80, 85), (80, 86), (81, 87)]
        self.assertEqual(completion_lead(clocks, base(USE), COMPLETION_CLOCK), 6)
        self.assertEqual(completion_lead(clocks, base(ATTACK), COMPLETION_CLOCK), 6)
        with self.assertRaisesRegex(ValueError, 'Consistent source command lead'):
            completion_lead(clocks, base(ATTACK), None)

    def test_direction_only_subtick_keeps_the_primary_attack(self):
        self.assertEqual(completion_lead([(80, 86)], base(ATTACK | LEFT, LEFT, step(LEFT)),
                                         COMPLETION_CLOCK), 6)

    def test_rejects_action_subticks_and_unmatched_direction(self):
        for command in (base(ATTACK, ATTACK, step(ATTACK)), base(ATTACK, LEFT, step(LEFT)),
                        base(ATTACK | LEFT, LEFT, step(LEFT, when=1))):
            with self.subTest(command=command), self.assertRaisesRegex(ValueError, 'Subtick input'):
                completion_lead([(80, 86)], command, COMPLETION_CLOCK)

    def test_rejects_weapon_selection_and_an_earlier_prediction_horizon(self):
        with self.assertRaisesRegex(ValueError, 'selects a weapon'):
            completion_lead([(80, 86)], base(ATTACK) + varint(SELECT, 2), COMPLETION_CLOCK)
        with self.assertRaisesRegex(ValueError, 'earlier command'):
            completion_lead([(79, 85), (81, 86)], base(ATTACK), COMPLETION_CLOCK)


if __name__ == '__main__':
    unittest.main()
