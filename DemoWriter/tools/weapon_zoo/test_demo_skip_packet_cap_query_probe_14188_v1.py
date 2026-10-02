import importlib.util
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / 'tools/weapon_zoo/run_demo_skip_packet_cap_query_probe_14188_v1.py'
spec = importlib.util.spec_from_file_location('cap_query_probe_under_test', RUNNER)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Function:
    def __init__(self, callback): self.callback = callback
    def __call__(self, *args): return self.callback(*args)


class Kernel:
    def __init__(self):
        self.OpenProcess = Function(lambda *args: 1)
        self.GetExitCodeProcess = Function(lambda handle, ptr: (setattr(ptr._obj, 'value', 0) or 1))
        self.CloseHandle = Function(lambda *args: 1)


class Session:
    def __init__(self, path, pid):
        self.path = Path(path) / 'session.json'
        self.data = {'cs2_pid': pid, 'expected_process_start_utc_ticks': 987654321,
                     'owner_token': 'cap_query_probe_fixture', 'owner_token_verified': True,
                     'demo_sha256_pin': module.parent.CANDIDATE_SHA, 'cs2_exited': pid is None,
                     'lookat_restored': pid is None, 'pid_released': 1234 if pid is None else None}

    def assert_owned(self):
        return True


class CapQueryProbeTests(unittest.TestCase):
    def _run_case(self, *, fail_command=None):
        events = []
        state = {'closed': False, 'owner': None, 'cleanup': None}

        class FakeNC:
            def __init__(self, *args): self.closed = False
            def connect(self): events.append(('connect',))
            def command(self, commands, timeout=5):
                command = list(commands)[0]
                events.append(('command', command))
                if command == fail_command:
                    raise TimeoutError('fixture query transport failure')
                if command == 'demo_timescale 1': return 'timescale set to 1\n'
                return f'RAW<{command}>\nAG2MARK'
            def stable_tick(self, reads, timeout): return 1548
            def close(self): self.closed = True; events.append(('close',))

        helper = types.SimpleNamespace(NetCon=FakeNC, base=types.SimpleNamespace(game_processes=lambda: []))
        helper.Session = lambda path, port: state['cleanup'] if state['closed'] else state['owner']
        helper.seek_paused_tick = lambda nc, tick: (events.append(('seek', tick)) or {'demo_tick': tick})
        pose = types.SimpleNamespace(passive_query=types.SimpleNamespace(
            record_console_commands=lambda *args: events.append(('record-console',))))
        startup = types.SimpleNamespace(pause_first_load=lambda *args: (events.append(('startup',)) or {'observed': True}))
        parent = module.parent
        real_load = parent.v9.load

        def load_mock(path, name):
            path = Path(path)
            if path == Path(module.base.PASSIVE): return types.SimpleNamespace(load_helper=lambda *args: helper)
            if path == Path(module.base.POSE17): return pose
            if path == Path(parent.v9.STARTUP_PATH): return startup
            return real_load(path, name)

        with tempfile.TemporaryDirectory(dir=ROOT / '.scratch', prefix='cap-query-probe-case-') as td:
            out = Path(td) / 'case'
            state['owner'] = Session(out, 1234)
            state['cleanup'] = Session(out, None)

            def fake_call(args, logpath, **kwargs):
                argv = [str(x) for x in args]
                if 'launch' in argv:
                    out.mkdir(exist_ok=True)
                    (out / 'session.json').write_text(json.dumps(state['owner'].data), encoding='utf-8')
                elif 'finish' in argv:
                    events.append(('finish',))
                    state['closed'] = True
                    (out / 'session.json').write_text(json.dumps(state['cleanup'].data), encoding='utf-8')
                return types.SimpleNamespace(returncode=0, stdout='', stderr='')

            case = module._query_case()
            with module.installed(), patch.object(parent.v9, 'load', side_effect=load_mock), \
                 patch.object(module.base, 'call', side_effect=fake_call), \
                 patch.object(module.base, 'owner_state', return_value=state['owner']), \
                 patch.object(module.parent, 'exact_public_tick', side_effect=lambda helper, nc, tick:
                              [{'stable_reads': [tick, tick], 'tick': tick} for _ in range(2)]), \
                 patch('ctypes.WinDLL', return_value=Kernel()):
                error = None
                try:
                    stage = module.base.run_case({}, case, out)
                except Exception as ex:
                    error = ex
                    stage = json.loads((out / 'partial-evidence.json').read_text(encoding='utf-8'))
            saved = [json.loads((out / f'query-{i:02d}.json').read_text(encoding='utf-8'))
                     for i in range(1, len(stage.get('queries', [])) + 1)]
            return stage, events, saved, error

    def test_raw_queries_saved_in_order_without_setter_or_memory_reader(self):
        stage, events, saved, error = self._run_case()
        self.assertIsNone(error)
        commands = [e[1] for e in events if e[0] == 'command']
        self.assertEqual(commands[-4:], list(module.QUERY_COMMANDS))
        self.assertNotIn('demo_max_consecutive_skip_packets 10000', commands)
        self.assertEqual(len(stage['queries']), 4)
        for row, command in zip(saved, module.QUERY_COMMANDS):
            self.assertEqual(row['command'], command)
            self.assertEqual(row['raw_reply'], f'RAW<{command}>\nAG2MARK')
        self.assertEqual(stage['cleanup_errors'], [])
        first_query = next(i for i, e in enumerate(events) if e[0] == 'command' and e[1] in module.QUERY_COMMANDS)
        self.assertLess(first_query, events.index(('close',)))
        self.assertLess(events.index(('close',)), events.index(('finish',)))

    def test_query_error_is_preserved_and_owned_session_still_finishes(self):
        stage, events, saved, error = self._run_case(fail_command=module.QUERY_COMMANDS[0])
        self.assertIsInstance(error, TimeoutError)
        self.assertIn('diagnostic_error', stage)
        self.assertEqual(stage['diagnostic_error']['type'], 'TimeoutError')
        self.assertIn(('close',), events)
        self.assertIn(('finish',), events)
        self.assertEqual(stage['cleanup_errors'], [])
        self.assertTrue(stage['cleanup']['normal_finish'])
        self.assertEqual(saved, [])

    def test_plan_is_single_typed_read_only_probe_and_pins_dependencies(self):
        with module.installed(), tempfile.TemporaryDirectory(dir=ROOT / '.scratch', prefix='cap-query-plan-') as td:
            plan_path = Path(td) / 'plan.json'
            output = ROOT / '.scratch' / (Path(td).name + '-output')
            plan = module.base.make_plan(plan_path, output)
            self.assertEqual(plan['schema'], 'owned-demo-skip-packet-cap-query-plan.14188.v1')
            self.assertEqual(len(plan['cases']), 1)
            self.assertEqual(plan['probe_contract']['commands'], list(module.QUERY_COMMANDS))
            self.assertTrue(plan['probe_contract']['expected_read_only'])
            self.assertFalse(plan['acceptance'])
            self.assertIn(str(module.PARENT_PATH.resolve()), plan['inputs'])
            self.assertIn(str(module.CAP_REGISTRATION.resolve()), plan['inputs'])


if __name__ == '__main__':
    unittest.main()
