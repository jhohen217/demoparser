"""Real frozen acquire/main; replace process/memory census I/O only. No native."""
import contextlib
import copy
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

def load(path, name):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s)
    sys.modules[name] = m
    s.loader.exec_module(m)
    return m

class MemoryReader:
    def __init__(self): self.reads = 0
    def read(self, address, size):
        self.reads += 1
        return bytes(size)

class FailureEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wrapper = load(HERE / 'read_world_failure_evidence_14188_v1.py', 'test_fail_evidence_wrapper')
        cls.world2 = load(HERE / 'read_owned_world_14188_v2.py', 'test_frozen_world2_fail_evidence')
        cls.world4 = load(HERE / 'read_owned_world_14188_v4.py', 'test_frozen_world4_fail_evidence')
        cls.reference = json.loads((ROOT / '.scratch/final-14188-backward-hud-world-v4-root/backward-1549-target-298.json').read_text())
        snapshot = cls.reference['after']
        pawn = next(r for r in snapshot['player_pawns'] if r['pawn']['index'] == 298)
        owner = pawn['pawn']['handle']
        worlds = [r for r in snapshot['world_weapons'] if r['presentation'].get('owner', {}).get('handle') == owner]
        cls.snapshot = {'player_pawns': [pawn], 'world_weapons': worlds, 'hud_models': snapshot['hud_models'], 'resource_models': []}
        cls.schema = json.loads(cls.world2.SCHEMA.read_text())['classes']

    def fixture(self, module, clocks):
        """Patch the native I/O boundary, retaining original acquire and guards."""
        stack = contextlib.ExitStack()
        memory = MemoryReader()
        clock_calls = []
        def clock(*args):
            clock_calls.append(len(clock_calls))
            return copy.deepcopy(clocks[len(clock_calls)-1])
        stack.enter_context(patch.object(module.owned, 'clock', side_effect=clock))
        stack.enter_context(patch.object(module.census, 'stable_identity_census', side_effect=lambda *a, **k: copy.deepcopy(self.snapshot)))
        # Only ancillary memory samplers are stubbed; summary/comparison/guards stay real.
        stack.enter_context(patch.object(module.owned.observer, 'read_state', return_value=copy.deepcopy(self.reference['observer_camera'])))
        pawn = int(self.snapshot['player_pawns'][0]['pawn']['entity'], 0)
        scene = 0x100000
        stack.enter_context(patch.object(module.owned, 'pointer', side_effect=lambda r, a: pawn if a == scene+self.schema['CGameSceneNode']['fields']['m_pOwner'] else scene))
        actual_load = module.load
        readiness = actual_load(module.READINESS, 'failure_test_readiness_io')
        history = actual_load(module.HISTORY, 'failure_test_history_io')
        render = actual_load(module.RENDER_OBJECTS, 'failure_test_render_io')
        stack.enter_context(patch.object(readiness, 'snapshot', return_value={'interpolation_banks': [{'variables': {'entries': []}}]}))
        stack.enter_context(patch.object(history, 'snapshot', return_value={'raw_memory_fixture': True}))
        stack.enter_context(patch.object(render, 'snapshot', return_value={'raw_memory_fixture': True}))
        def source_load(path, name):
            return {module.READINESS: readiness, module.HISTORY: history, module.RENDER_OBJECTS: render}.get(path) or actual_load(path, name)
        stack.enter_context(patch.object(module, 'load', side_effect=source_load))
        return stack, memory, clock_calls

    def clocks(self, count):
        return [{'pointer': 0x200000, 'client_frame': 100+i, 'client_time': 1799.640625, 'client_tick': 115177} for i in range(count)]

    def actual_cli(self, module, kind, output, operation):
        # capture is the process-opening boundary. Its acquire is the real frozen function.
        with patch.object(module, 'capture', side_effect=operation):
            self.wrapper.invoke(module, kind, ['--pid','1','--expected-process-start-utc-ticks','2','--owner-token','fixture','--target-index','298','--output',str(output)], output)

    def test_actual_world2_held_cursor_failure_retains_both_passes_no_new_reads(self):
        c = self.clocks(3); c[2]['client_tick'] += 1
        stack, memory, calls = self.fixture(self.world2, c)
        with stack, tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td:
            output = Path(td)/'world.json'
            with self.assertRaisesRegex(ValueError, 'Held cursor changed during world census'):
                self.actual_cli(self.world2, 'world2', output, lambda args: self.world2.acquire(memory,0,0,1,self.schema,298))
            sidecar = json.loads(Path(str(output)+'.failure.json').read_text())
            acquire = next(f for f in sidecar['frames'] if f['function']=='acquire')
            self.assertEqual(acquire['existing_locals']['clocks'], c)
            self.assertEqual(acquire['clock_comparison']['versus_first'][2]['changed_cursor_fields'], ['client_tick'])
            self.assertEqual(acquire['existing_locals']['first']['player_pawns'], self.snapshot['player_pawns'])
            self.assertEqual(acquire['existing_locals']['second']['player_pawns'], self.snapshot['player_pawns'])
            self.assertEqual(len(calls),3); self.assertEqual(memory.reads,0)
            self.assertTrue(sidecar['measurement_unadmitted']); self.assertFalse(sidecar['acceptance']); self.assertFalse(output.exists())

    def test_actual_world3_ancillary_failure_visible_through_world4_trace(self):
        m = self.world4.old
        c = self.clocks(4); c[3]['client_time'] += .5
        stack, memory, calls = self.fixture(m, c)
        with stack, tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td:
            output = Path(td)/'world.json'
            with self.assertRaisesRegex(ValueError, 'Ancillary observation moved held cursor'):
                self.actual_cli(self.world4, 'world4', output, lambda args: m.acquire(memory,0,0,1,self.schema,298))
            sidecar=json.loads(Path(str(output)+'.failure.json').read_text())
            frame=next(f for f in sidecar['frames'] if f['function']=='acquire')
            self.assertEqual(frame['existing_locals']['clocks'],c)
            self.assertEqual(frame['clock_comparison']['versus_first'][3]['changed_cursor_fields'],['client_time'])
            self.assertIn('first',frame['existing_locals']);self.assertIn('second',frame['existing_locals'])
            self.assertIn('body_observations',frame['existing_locals']);self.assertEqual(len(calls),4)
            self.assertFalse(output.exists());self.assertGreater(memory.reads,0)

    def test_success_runs_original_main_output_unchanged_no_sidecar(self):
        c=self.clocks(4);stack,memory,calls=self.fixture(self.world2,c)
        with stack,tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td:
            output=Path(td)/'world.json';captured=io.StringIO()
            with contextlib.redirect_stdout(captured):
                self.actual_cli(self.world2,'world2',output,lambda args:self.world2.acquire(memory,0,0,1,self.schema,298))
            result=json.loads(output.read_text());line=json.loads(captured.getvalue())
            self.assertEqual(result['raw_clock_bracket'],c);self.assertTrue(result['comparison']['verified'])
            self.assertEqual(line['path'],str(output));self.assertEqual(line['sha256'],self.wrapper.sha(output))
            self.assertEqual(len(calls),4);self.assertFalse(Path(str(output)+'.failure.json').exists())

    def test_retention_write_failure_preserves_original_exception_and_no_retry(self):
        c=self.clocks(3);c[1]['pointer']+=8;stack,memory,calls=self.fixture(self.world2,c)
        with stack,tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td,patch.object(self.wrapper,'save_failure',side_effect=OSError('fixture disk error')):
            output=Path(td)/'world.json';stderr=io.StringIO()
            with contextlib.redirect_stderr(stderr),self.assertRaisesRegex(ValueError,'Held cursor changed during world census'):
                self.actual_cli(self.world2,'world2',output,lambda args:self.world2.acquire(memory,0,0,1,self.schema,298))
            self.assertIn('fixture disk error',stderr.getvalue());self.assertEqual(len(calls),3)
            self.assertFalse(output.exists());self.assertFalse(Path(str(output)+'.failure.json').exists())

    def test_unsafe_and_existing_outputs_refuse_before_reader(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'.scratch') as td:
            output=Path(td)/'world.json';output.write_text('existing')
            with patch.object(self.world2,'main',side_effect=AssertionError('reader reached')) as main:
                for out in [output,ROOT/'reports'/'unsafe-world.json']:
                    with self.assertRaises(ValueError):self.wrapper.invoke(self.world2,'world2',[],out)
                main.assert_not_called()
            self.assertEqual(output.read_text(),'existing')

    def test_frame_change_is_labeled_separately_and_all_raw_frames_retained(self):
        c=self.clocks(3);rows=self.wrapper.clock_comparison(c)
        self.assertEqual(rows['versus_first'][2]['changed_cursor_fields'],[])
        self.assertTrue(rows['versus_first'][2]['frame_changed'])
        self.assertEqual(c[2]['client_frame'],102)

if __name__=='__main__':unittest.main(verbosity=2)
