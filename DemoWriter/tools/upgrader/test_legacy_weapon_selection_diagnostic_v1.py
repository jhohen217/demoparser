import unittest

from .build_legacy_weapon_selection_diagnostic_v1 import edit_commands
from .external_cs2_upgrader_v1 import wire


def number(tag, value):
    return wire.encvar(tag << 3) + wire.encvar(value)


def blob(tag, value):
    return wire.encvar((tag << 3) | 2) + wire.encvar(len(value)) + value


class LegacyWeaponSelectionDiagnosticTests(unittest.TestCase):
    def message(self, *, selection=True, client=104, server=110, delta=False):
        base = number(2, client)+number(14, 0x40021)+blob(4, b'angle')
        if selection:
            base += number(9, 0x15)
        command = blob(1, base)+blob(2, b'input history')
        wrapper = blob(1, command)+number(2, 222)+number(3, 8)+number(4, server)+number(5, client)
        if delta:
            wrapper += blob(6, b'delta')
        return blob(1, wrapper)

    def test_removes_one_full_command_selection_preserving_other_bytes(self):
        edits = []
        other_pawn = blob(1, blob(1, blob(1, number(14, 0x80021)+number(9, 0x15))))
        actual = edit_commands(other_pawn+self.message(), 10, 100, {0x40021: 0x60015}, edits)
        self.assertEqual(actual, other_pawn+self.message(selection=False))
        self.assertEqual(edits, [dict(label=10, pawn_wire=0x40021, incoming=0x60015, selector=0x15,
                                      client_tick=104, server_tick=110)])

    def test_other_selection_is_retained(self):
        edits = []
        self.assertEqual(edit_commands(self.message(), 10, 100, {0x40021: 0x60017}, edits), self.message())
        self.assertEqual(edits, [])

    def test_refuses_incompatible_clock_or_delta_encoding(self):
        for command in (self.message(client=110), self.message(server=111), self.message(delta=True)):
            with self.assertRaisesRegex(ValueError, 'Exact full legacy command'):
                edit_commands(command, 10, 100, {0x40021: 0x60015}, [])
