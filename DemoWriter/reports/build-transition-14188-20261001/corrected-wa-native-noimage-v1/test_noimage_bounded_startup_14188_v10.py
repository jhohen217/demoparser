"""Exercise the production startup with the actual frozen stable-tick method."""
import ast, importlib.util, json, sys, tempfile, types, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('bounded_startup_actual', HERE/'run_corrected_combined_noimage_14188_v10.py')
m = importlib.util.module_from_spec(spec); sys.modules[spec.name] = m; spec.loader.exec_module(m)
BASE = Path('H:/ag2-parity/native-finalization-20260930/graceful-finish-helper-scratch/scripts/ag2-native-pose-capture.py')
class Clock:
    value = 0
    def monotonic(self): return self.value
    def sleep(self, t): self.value += t
class Tests(unittest.TestCase):
    def case(self, hold_ack='direct', resume_ack='direct', cursor=14, stays_held=True, wrong_fresh_ack=False, helper_tick=0, owner=True):
        with tempfile.TemporaryDirectory(dir=m.SCRATCH, prefix='bounded-startup-v10-cpu-') as directory:
            out = Path(directory); demo = out/'candidate.dem'; demo.write_bytes(b'CPU')
            clock = Clock(); calls = []; stable_calls = []
            tree = ast.parse(BASE.read_text())
            cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'NetCon')
            method = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'stable_tick')
            namespace = {'time': clock}
            exec(compile(ast.Module(body=[method], type_ignores=[]), str(BASE), 'exec'), namespace)
            class Net:
                held = False; resume = False; reads = 0; pending = ''
                def marked_tick(self):
                    clock.value += 2.5; self.reads += 1
                    return cursor if self.held and stays_held else self.reads
                def stable_tick(self, reads, timeout):
                    stable_calls.append((reads, timeout))
                    return namespace['stable_tick'](self, reads, timeout)
                def command(self, commands, timeout):
                    calls.append(commands)
                    if commands == ['demo_marktick']:
                        tick = cursor + 1 if wrong_fresh_ack else cursor
                        return f"Marked tick {tick} in '{demo}'\r\n"
                    if commands[0] == 'demo_step_tick 1':
                        self.held = True; mode = hold_ack
                    elif 'demo_resume' in commands:
                        self.resume = True; mode = resume_ack
                    else: raise AssertionError(commands)
                    self.pending = commands[-1][5:] + '\r\n'
                    return self.pending if mode == 'direct' else self.pending * 2 if mode == 'duplicate' else ''
                def drain(self, seconds):
                    calls.append(('drain', seconds))
                    mode = resume_ack if self.resume else hold_ack
                    return self.pending if mode == 'async' else ''
            class Session:
                data = {'demo_path': str(demo), 'demo_sha256_pin': m.sha(demo), 'paused_after_load_demo_tick': helper_tick, 'owner_token': 'cpu'}
                def assert_owned(self): m.require(owner, 'owner absent')
            result = error = None
            try: result = m.resume_first_load(Net(), types.SimpleNamespace(), demo, Session(), out)
            except BaseException as ex: error = ex
            files = {p.name: json.loads(p.read_text()) for p in out.glob('*.json')}
            return result, error, calls, stable_calls, files
    def test_drifting_slow_start_is_held_by_one_step_before_reads(self):
        r, e, calls, stable, files = self.case()
        self.assertIsNone(e, repr(e)); self.assertEqual(calls[0][0], 'demo_step_tick 1')
        self.assertEqual(sum(isinstance(c, list) and c[0] == 'demo_step_tick 1' for c in calls), 1)
        self.assertEqual(sum(isinstance(c, list) and 'demo_resume' in c for c in calls), 1)
        self.assertFalse(any(isinstance(c, list) and any(x.startswith('playdemo') or x.startswith('demo_goto') for x in c) for c in calls))
        self.assertEqual(stable, [(3,20)] + [(3,8)]*4)
        self.assertEqual(r['actual_initial_tick'], 14); self.assertEqual(r['startup_bounded_step']['fresh_marker_count'], 1)
        self.assertTrue(r['startup_bounded_step_applied']); self.assertIn('first-load-startup-step-acknowledgement.json', files)
    def test_hold_marker_missing_or_duplicate_rejects_before_stability(self):
        for mode in ['missing', 'duplicate']:
            r,e,c,s,f = self.case(hold_ack=mode)
            self.assertIsInstance(e, ValueError); self.assertEqual(s, [])
            self.assertFalse(any(isinstance(x,list) and 'demo_resume' in x for x in c)); self.assertIn('first-load-startup-step-acknowledgement.json', f)
    def test_async_hold_and_resume_each_have_one_receive_only_drain(self):
        r,e,c,*_ = self.case(hold_ack='async', resume_ack='async')
        self.assertIsNone(e); self.assertEqual(c.count(('drain',2.0)), 2)
        self.assertEqual(r['startup_bounded_step']['bounded_step_dispatches'], 1)
    def test_failed_bounded_hold_never_resumes(self):
        r,e,c,s,f = self.case(stays_held=False)
        self.assertIsInstance(e, TimeoutError); self.assertEqual(s, [(3,20)])
        self.assertFalse(any(isinstance(x,list) and 'demo_resume' in x for x in c))
    def test_fresh_cursor_ack_still_must_match(self):
        r,e,c,s,f = self.case(wrong_fresh_ack=True)
        self.assertIsInstance(e, ValueError); self.assertIn('first-load-fresh-tick-ack.json', f)
    def test_noninteger_or_outside_initial_cursor_rejects(self):
        for cursor in [-1,601,False,14.0]:
            r,e,*_ = self.case(cursor=cursor); self.assertIsInstance(e, ValueError)
    def test_owner_and_helper_metadata_gate_precede_any_command(self):
        for kwargs in [{'owner':False}, {'helper_tick':False}, {'helper_tick':1}]:
            r,e,c,*_ = self.case(**kwargs); self.assertIsInstance(e, ValueError); self.assertEqual(c, [])
    def test_resume_missing_or_duplicate_still_rejects(self):
        for mode in ['missing','duplicate']:
            r,e,c,s,f = self.case(resume_ack=mode); self.assertIsInstance(e, ValueError)
            self.assertIn('first-load-resume-acknowledgement.json', f)
    def test_all_post_startup_operations_and_closure_are_unchanged(self):
        old=(HERE/'run_corrected_combined_noimage_14188_v9.py').read_text()
        new=Path(m.__file__).read_text()
        self.assertEqual(old.split('def restart_paused(',1)[1].replace('.14188.v9','.14188.v10'),new.split('def restart_paused(',1)[1])
if __name__ == '__main__': unittest.main(verbosity=2)
