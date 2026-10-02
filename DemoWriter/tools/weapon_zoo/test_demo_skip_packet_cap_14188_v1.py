import unittest
from tools.weapon_zoo import demo_skip_packet_cap_14188_v1 as cap


class FakeNetCon:
    def __init__(self, value=2500, *, set_raises_after_apply=False):
        self.value = value
        self.calls = []
        self.set_raises_after_apply = set_raises_after_apply

    def command(self, commands, timeout=5):
        commands = list(commands)
        self.calls.append((commands, timeout))
        if commands == [cap.CAP_NAME]:
            return f'{cap.CAP_NAME} = {self.value}\n'
        name, value = commands[0].split()
        if name != cap.CAP_NAME:
            raise AssertionError(commands)
        self.value = int(value)
        if self.set_raises_after_apply:
            self.set_raises_after_apply = False
            raise TimeoutError('setter acknowledgement lost after dispatch')
        return f'{name} set to {value}\n'


class SkipPacketCapTests(unittest.TestCase):
    def test_strict_typed_query_parser(self):
        self.assertEqual(cap.parse_readback('demo_max_consecutive_skip_packets = 2500\n'), 2500)
        for text in ('unknown command', 'demo_max_consecutive_skip_packets = -1',
                     'demo_max_consecutive_skip_packets = 1.5',
                     'demo_max_consecutive_skip_packets = 2500\n'
                     'demo_max_consecutive_skip_packets = 2500\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                cap.parse_readback(text)

    def test_bounded_lease_restores_exact_original(self):
        nc = FakeNetCon()
        checks = []
        lease = cap.acquire_skip_packet_cap(nc, lambda: checks.append('owner'))
        self.assertEqual((lease['original'], lease['temporary']), (2500, 10000))
        self.assertEqual(nc.value, 10000)
        restored = cap.restore_skip_packet_cap(nc, lambda: checks.append('owner'))
        self.assertTrue(restored['restored'])
        self.assertEqual(nc.value, 2500)
        self.assertFalse(hasattr(nc, cap.LEASE_ATTR))
        self.assertGreaterEqual(len(checks), 6)

    def test_unexpected_baseline_refuses_before_mutation(self):
        nc = FakeNetCon(2501)
        with self.assertRaisesRegex(ValueError, 'baseline differs'):
            cap.acquire_skip_packet_cap(nc, lambda: None)
        self.assertEqual(nc.value, 2501)
        self.assertEqual(nc.calls, [([cap.CAP_NAME], 8)])

    def test_restore_refuses_foreign_intervening_value(self):
        nc = FakeNetCon()
        cap.acquire_skip_packet_cap(nc, lambda: None)
        nc.value = 4000
        with self.assertRaisesRegex(ValueError, 'changed outside this lease'):
            cap.restore_skip_packet_cap(nc, lambda: None)
        self.assertEqual(nc.value, 4000)

    def test_set_ack_failure_leaves_restorable_lease(self):
        nc = FakeNetCon(set_raises_after_apply=True)
        with self.assertRaisesRegex(TimeoutError, 'acknowledgement lost'):
            cap.acquire_skip_packet_cap(nc, lambda: None)
        restored = cap.restore_skip_packet_cap(nc, lambda: None)
        self.assertTrue(restored['restored'])
        self.assertEqual(nc.value, 2500)

    def test_only_bounded_increase_is_allowed(self):
        nc = FakeNetCon()
        for temporary in (2500, 10001, True, '10000'):
            with self.subTest(temporary=temporary), self.assertRaises(ValueError):
                cap.acquire_skip_packet_cap(nc, lambda: None, temporary=temporary)
        self.assertEqual(nc.value, 2500)


if __name__ == '__main__':
    unittest.main()
