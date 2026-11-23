import unittest

from .legacy_prediction_clock_v1 import full_command, length_field, rebase_full_command, value, wire


def integer(tag, value):
    return wire.encvar(tag << 3) + wire.encvar(value)


def history(player, render, *, interpolation=False):
    entry = integer(4, render) + integer(6, player)
    if interpolation:
        pair = integer(1, render-1) + integer(2, render)
        entry += b''.join(length_field(i, pair) for i in (13, 14, 15))
    return entry


def command(entries, *, attack_index=None):
    base = integer(2, 195) + length_field(18, b'input')
    user = length_field(1, base) + b''.join(length_field(2, entry) for entry in entries)
    if attack_index is not None:
        user += integer(6, attack_index)
    return length_field(1, user) + integer(4, 200) + integer(5, 195)


class LegacyPredictionClockTests(unittest.TestCase):
    def test_normalizes_other_history_and_keeps_indexed_attack_bytes(self):
        attack = history(200, 195, interpolation=True)
        output, count, protected = rebase_full_command(
            command([history(199, 194), attack, history(200, 195)], attack_index=1), 200
        )
        user, base = full_command(output)
        entries = [entry for tag, kind, entry, _ in wire.fields(user) if (tag, kind) == (2, 2)]
        self.assertEqual(entries, [history(199, 198), attack, history(200, 199)])
        self.assertEqual((count, protected), (2, 1))
        self.assertEqual(value(user, 6, 0), 1)
        self.assertEqual(value(output, 4, 0), 200)
        self.assertEqual(value(output, 5, 0), 199)
        self.assertEqual(value(base, 2, 0), 199)
        self.assertEqual(value(base, 17, 0), 256)
        self.assertEqual(value(base, 18, 2), b'input')

    def test_rejects_unindexed_interpolation_and_invalid_index(self):
        entries = [history(200, 195, interpolation=True)]
        for index in (None, 1):
            with self.subTest(index=index), self.assertRaises(ValueError):
                rebase_full_command(command(entries, attack_index=index), 200)

    def test_normalizes_an_ordinary_command_without_attack(self):
        _, count, protected = rebase_full_command(command([history(200, 195)]), 200)
        self.assertEqual(count, 1)
        self.assertIsNone(protected)
