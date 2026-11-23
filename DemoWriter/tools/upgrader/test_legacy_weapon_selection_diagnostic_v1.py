import hashlib
import unittest

from replace_resource_manifest_paths import _encode_network_message

from .build_legacy_weapon_selection_diagnostic_v1 import edit_commands, edit_packet, matched_edges, recorded_edges
from .external_cs2_upgrader_v1 import wire


def number(tag, value):
    return wire.encvar(tag << 3) + wire.encvar(value)


def blob(tag, value):
    return wire.encvar((tag << 3) | 2) + wire.encvar(len(value)) + value


class LegacyWeaponSelectionDiagnosticTests(unittest.TestCase):
    def message(self, *, selection=True, client=104, server=110, delta=False, buttons=None, subtick=False):
        base = number(2, client)+number(14, 0x40021)+blob(4, b'angle')
        if selection:
            base += number(9, 0x15)
        if buttons is not None:
            base += blob(3, number(1, buttons)+number(2, 15)+number(3, 12))
        if subtick:
            base += blob(18, b'subtick movement')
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

    def test_plant_clears_primary_attack_and_preserves_every_other_field(self):
        edits = []
        message = self.message(selection=False, buttons=1033)
        actual = edit_commands(message, 10, 100, {0x40021: 0x60015}, edits, {0x40021})
        self.assertEqual(actual, self.message(selection=False, buttons=1032))
        self.assertEqual(edits, [dict(label=10, pawn_wire=0x40021, incoming=0x60015,
                                     attack_before=1033, attack_after=1032,
                                     client_tick=104, server_tick=110)])

    def test_omit_plant_removes_one_command_and_keeps_the_other_actor(self):
        command = self.message(selection=False, buttons=1033)
        other_actor = blob(1, blob(1, blob(1, number(14, 0x80021)+number(9, 0x15))))
        edits = []
        actual = edit_commands(command+other_actor, 10, 100, {0x40021: 0x60015}, edits,
                               {0x40021}, omit_plants=True)
        self.assertEqual(actual, other_actor)
        self.assertEqual(edits, [dict(label=10, pawn_wire=0x40021, incoming=0x60015,
                                     attack_before=1033, client_tick=104, server_tick=110,
                                     omitted_command_sha256=hashlib.sha256(command).hexdigest().upper())])

    def test_omit_plant_removes_empty_user_commands_message(self):
        command = self.message(selection=False, buttons=1033)
        other = _encode_network_message(4, number(1, 110))
        network = _encode_network_message(76, command) + other
        packet = number(1, 27) + blob(3, network.tobytes())
        actual = edit_packet(packet, 10, 100, {0x40021: 0x60015}, [], {0x40021}, omit_plants=True)
        self.assertEqual(actual, number(1, 27) + blob(3, other.tobytes()))

    def test_screen_admits_one_full_plant_completion_command(self):
        edge = dict(label=10, pawn_wire=0x40021, incoming=0x60015, plant=True)
        edges = {10: {0x40021: edge}}
        message = self.message(selection=False, buttons=1033)
        exact = [row[2] for row in wire.fields(message)]
        self.assertEqual(matched_edges(100, edges, {(10, 0x40021): exact}),
                         ([dict(pawn_wire=0x40021, edges=[edge])], []))
        for commands in ([], exact*2, [row[2] for row in wire.fields(
                self.message(selection=False, buttons=1033, subtick=True))],
                [row[2] for row in wire.fields(self.message(buttons=1033))]):
            with self.subTest(commands=commands):
                self.assertEqual(matched_edges(100, edges, {(10, 0x40021): commands}), ([], [edge]))

    def test_screen_requires_adjacent_generations_and_same_actor_plant_and_equip(self):
        def hold(handle, start, end, class_name):
            return dict(pawn_wire=0x40021, handle=handle, start=start, end=end, begin_kind='active_change',
                        weapon_generation=dict(entity=handle & 16383, serial=handle >> 14, class_name=class_name))

        intents = dict(checkpoints=[], hold_intervals=[
            hold(0x50016, 4, 9, 'CC4'), hold(0x60015, 10, 18, 'CWeaponAWP')])
        plant = dict(tick=10, name='bomb_planted', keys=dict(userid=8, userid_pawn=0xFA0021))
        equip = dict(tick=10, name='item_equip', keys=dict(userid=8))
        self.assertTrue(recorded_edges(intents, [plant, equip])[10][0x40021]['plant'])
        self.assertFalse(recorded_edges(intents, [plant])[10][0x40021]['plant'])
        self.assertFalse(recorded_edges(intents, [plant, dict(equip, keys=dict(userid=7))])[10][0x40021]['plant'])
        self.assertFalse(recorded_edges(dict(intents, checkpoints=[10]), [plant, equip]))
