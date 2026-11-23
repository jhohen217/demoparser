import struct
import unittest

from .legacy_inspect_intent_v1 import INSPECT_BUTTON, inspect_input
from .legacy_prediction_clock_v1 import length_field, wire


def scalar(tag, value):
    return wire.encvar(tag << 3) + wire.encvar(value)


def command(held=0, changed=0, subtick=b''):
    buttons = scalar(1, held) + scalar(2, changed)
    base = length_field(3, buttons)
    if subtick:
        base += length_field(18, subtick)
    return length_field(1, length_field(1, base))


class InspectIntentTests(unittest.TestCase):
    def test_press_hold_and_release(self):
        for held, changed in ((True, True), (True, False), (False, True)):
            with self.subTest(held=held, changed=changed):
                observed = inspect_input(command(8 | (INSPECT_BUTTON if held else 0),
                                                 INSPECT_BUTTON if changed else 0))
                self.assertEqual(observed, dict(held=held, changed=changed, scroll=False, subticks=[]))
        self.assertIsNone(inspect_input(command(8, 8)))

    def test_subtick_edge_and_out_of_range_fraction(self):
        edge = scalar(1, INSPECT_BUTTON) + scalar(2, 1) + bytes([3 << 3 | 5])
        self.assertEqual(inspect_input(command(subtick=edge + struct.pack('<f', 0.5))),
                         dict(held=False, changed=False, scroll=False, subticks=[dict(pressed=True, when=0.5)]))
        with self.assertRaises(ValueError):
            inspect_input(command(subtick=edge + struct.pack('<f', 1.5)))
