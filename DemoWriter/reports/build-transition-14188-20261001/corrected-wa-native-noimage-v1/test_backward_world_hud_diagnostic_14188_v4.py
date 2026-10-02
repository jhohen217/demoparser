import ast,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load(HERE/'run_backward_world_hud_diagnostic_14188_v4.py','diag_v4')
class NC:
    def __init__(self,tick=6,ack_tick=None,file=None,duplicate=False,moving=False):self.tick=tick;self.ack_tick=tick if ack_tick is None else ack_tick;self.file=file;self.duplicate=duplicate;self.moving=moving;self.commands=[];self.stable=[]
    def command(self,commands,timeout):
        self.commands.append((commands,timeout))
        if commands==['demo_timescale 1','demo_pause']:return 'paused'
        if commands==['demo_marktick']:
            reply=f"Marked tick {self.ack_tick} in '{self.file}'"
            return reply+'\n'+reply if self.duplicate else reply
        raise AssertionError('Forbidden/repeated command')
    def stable_tick(self,n,timeout):
        self.stable.append((n,timeout))
        if self.moving:raise TimeoutError('moving cursor')
        return self.tick
class Tests(unittest.TestCase):
    def startup(self,**kwargs):
        with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as t:
            out=Path(t);demo=out/'candidate.dem';demo.write_bytes(b'pinned candidate')
            nc=NC(file=demo,**kwargs);owned=[]
            sess=types.SimpleNamespace(assert_owned=lambda:owned.append(True),data={'demo_path':str(demo),'demo_sha256_pin':m.sha(demo),'paused_after_load_demo_tick':0,'owner_token':'unique'})
            with patch.object(m,'exact_tick',side_effect=AssertionError('Redundant exact startup group forbidden')):
                r=m.pause_first_load(nc,object(),demo,sess,out)
            self.assertEqual(nc.commands,[(['demo_timescale 1','demo_pause'],8),(['demo_marktick'],8)])
            self.assertEqual(nc.stable,[(3,20)]);self.assertEqual(r['bounded_step_dispatches'],0)
            self.assertEqual(r['actual_initial_tick'],nc.tick);self.assertEqual(len(owned),4)
            self.assertEqual(json.loads((out/'first-load-pause-setup.json').read_text())['dispatch_count'],1)
            return r
    def test_observed6_and0_supported(self):
        self.startup(tick=6);self.startup(tick=0)
    def test_outside600_refuses(self):
        with self.assertRaisesRegex(ValueError,'outside'):self.startup(tick=601)
    def test_moving_cursor_refuses(self):
        with self.assertRaises(TimeoutError):self.startup(moving=True)
    def test_fresh_moving_ack_refuses(self):
        with self.assertRaisesRegex(ValueError,'acknowledgement'):self.startup(ack_tick=7)
    def test_duplicate_ack_refuses(self):
        with self.assertRaisesRegex(ValueError,'acknowledgement'):self.startup(duplicate=True)
    def test_wrong_filename_refuses(self):
        with tempfile.TemporaryDirectory(dir='C:/demoparser/DemoWriter/.scratch') as t:
            p=Path(t);demo=p/'d.dem';demo.write_bytes(b'x');nc=NC(file=p/'wrong.dem')
            s=types.SimpleNamespace(assert_owned=lambda:None,data={'demo_path':str(demo),'demo_sha256_pin':m.sha(demo),'paused_after_load_demo_tick':0,'owner_token':'unique'})
            with self.assertRaisesRegex(ValueError,'acknowledgement'):m.pause_first_load(nc,None,demo,s,p)
    def test_owner_failure_no_commands(self):
        nc=NC();s=types.SimpleNamespace(assert_owned=lambda:(_ for _ in ()).throw(ValueError('owner differs')))
        with self.assertRaisesRegex(ValueError,'owner differs'):m.pause_first_load(nc,None,None,s,None)
        self.assertEqual(nc.commands,[])
    def test_generated_exact_and_protected_measurement_closure(self):
        b=load(HERE/'build_backward_world_hud_diagnostic_14188_v4.py','builder');s=Path(m.__file__).read_text();parent=b.PARENT.read_text();self.assertEqual(s,b.render())
        def f(text):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
        old,new=f(parent),f(s)
        for name in old:
            if name not in ('prepare','pause_first_load','execute'):self.assertEqual(old[name],new[name],name)
        self.assertEqual(f(s.replace('owned-backward-world-hud-diagnostic-run.14188.v4','owned-backward-world-hud-diagnostic-run.14188.v3'))['execute'],old['execute'])
        self.assertIn("exact_tick(nc,anchor)",s);self.assertIn("exact_tick(nc,tick)",s)
if __name__=='__main__':unittest.main()
