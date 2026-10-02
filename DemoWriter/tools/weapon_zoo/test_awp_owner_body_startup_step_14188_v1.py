from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.weapon_zoo import awp_owner_body_startup_step_14188_v1 as startup


class Session:
    def __init__(self, demo: Path, claim=1):
        self.data = {
            'demo_path': str(demo),
            'demo_sha256_pin': startup._sha(demo),
            'paused_after_load_demo_tick': claim,
            'owner_token': 'owner-token-123',
        }
        self.checks = 0

    def assert_owned(self):
        self.checks += 1


class NetCon:
    def __init__(self, demo: Path, *, tick=3, echo='first', mark=None):
        self.demo = demo
        self.tick = tick
        self.echo_mode = echo
        self.mark_tick = tick if mark is None else mark
        self.commands = []
        self.stable_calls = []
        self.drains = 0
        self.mark_calls = 0

    def command(self, commands, timeout=5):
        self.commands.append((list(commands), timeout))
        if commands[0] == 'demo_step_tick 1':
            if self.echo_mode == 'first':
                return 'step complete\n' + commands[1].split(' ', 1)[1] + '\n'
            if self.echo_mode == 'duplicate':
                marker = commands[1].split(' ', 1)[1]
                return marker + '\n' + marker + '\n'
            return 'step complete\n'
        if commands == ['demo_marktick']:
            self.mark_calls += 1
            tick = 1 if self.mark_calls == 1 else self.mark_tick
            return f"Marked tick {tick} in '{self.demo}'"
        raise AssertionError(f'unexpected command {commands!r}')

    def drain(self, seconds):
        self.drains += 1
        if self.echo_mode == 'drain':
            step = next(row[0] for row in self.commands if row[0][0] == 'demo_step_tick 1')
            return step[1].split(' ', 1)[1] + '\n'
        return ''

    def stable_tick(self, reads, timeout):
        self.stable_calls.append((reads, timeout))
        if reads == 3 and timeout == 20:
            return self.tick
        if reads == 3 and timeout == 8:
            return self.tick
        raise AssertionError(f'unexpected stable_tick({reads},{timeout})')


class StartupStepTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.demo = self.root / 'candidate.dem'
        self.demo.write_bytes(b'qualified demo bytes')
        self.out = self.root / 'out'
        self.out.mkdir()
        self.sess = Session(self.demo)

    def tearDown(self):
        self.temp.cleanup()

    def test_one_bounded_step_records_actual_two_tick_cursor_without_assumption(self):
        nc = NetCon(self.demo, tick=3)
        row = startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
        self.assertEqual([x[0] for x in nc.commands], [
            ['demo_marktick'], ['demo_step_tick 1', nc.commands[1][0][1]], ['demo_marktick']
        ])
        self.assertTrue(nc.commands[1][0][1].startswith('echo AWP_OWNER_STARTUP_STEP_'))
        self.assertTrue(all(x[1] == 8 for x in nc.commands))
        self.assertEqual(nc.mark_calls, 2)
        self.assertEqual(nc.drains, 0)
        self.assertEqual(row['actual_initial_tick'], 3)
        self.assertEqual(row['stable_initial_cursor'], {'stable_reads': [3, 3], 'tick': 3})
        self.assertEqual(row['stable_cursor_after_fresh_ack'], {'stable_reads': [3, 3], 'tick': 3})
        self.assertFalse(row['public_tick_delta_assumed'])
        self.assertEqual(row['startup_bounded_step']['bounded_step_dispatches'], 1)
        self.assertEqual(row['startup_bounded_step']['demo_pause_dispatches'], 0)
        self.assertEqual(row['resume_dispatches'], 0)
        self.assertEqual(row['playdemo_dispatches'], 0)
        self.assertTrue((self.out / 'startup-pause-acknowledgement.json').is_file())

    def test_receive_only_drain_can_supply_the_unique_echo(self):
        nc = NetCon(self.demo, tick=7, echo='drain')
        row = startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
        self.assertEqual(nc.drains, 1)
        self.assertEqual(row['startup_bounded_step']['fresh_marker_count'], 1)
        self.assertEqual(nc.commands[1][0][0], 'demo_step_tick 1')

    def test_duplicate_echo_fails_before_any_cursor_or_marktick_followup(self):
        nc = NetCon(self.demo, echo='duplicate')
        with self.assertRaisesRegex(ValueError, 'absent or duplicated'):
            startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
        self.assertEqual([x[0] for x in nc.commands], [['demo_marktick'], ['demo_step_tick 1', nc.commands[1][0][1]]])
        self.assertEqual(nc.stable_calls, [])

    def test_mismatched_loaded_candidate_fails_before_dispatch(self):
        nc = NetCon(self.demo)
        self.sess.data['demo_sha256_pin'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'path/hash differs'):
            startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
        self.assertEqual(nc.commands, [])

    def test_untyped_or_out_of_range_startup_is_rejected(self):
        for claimed in (True, 2):
            with self.subTest(claimed=claimed):
                self.sess.data['paused_after_load_demo_tick'] = claimed
                nc = NetCon(self.demo)
                with self.assertRaisesRegex(ValueError, 'typed 0/1'):
                    startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
                self.assertEqual(nc.commands, [])
        self.sess.data['paused_after_load_demo_tick'] = 0
        nc = NetCon(self.demo, tick=601)
        with self.assertRaisesRegex(ValueError, '0..600'):
            startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
        self.assertEqual([x[0][0] for x in nc.commands], ['demo_marktick', 'demo_step_tick 1'])

    def test_wrong_fresh_marktick_ack_is_rejected(self):
        nc = NetCon(self.demo, mark=5)
        with self.assertRaisesRegex(ValueError, 'settled-tick acknowledgement'):
            startup.pause_first_load(nc, object(), self.demo, self.sess, self.out)
        self.assertEqual(nc.commands[-1][0], ['demo_marktick'])


if __name__ == '__main__':
    unittest.main()
