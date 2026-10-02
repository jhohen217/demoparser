import ast,hashlib,importlib.util,json,re,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parent
def load(p,name):
    s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load(D/'run_corrected_combined_noimage_14188_v4.py','async_v4')
flow=load(D/'test_noimage_flow_14188_v4.py','async_flow')
SOURCE=Path('H:/ag2-parity/native-finalization-20260930/ag2-current-native-pose-capture-hlae-side-v1.py')
assert hashlib.sha256(SOURCE.read_bytes()).hexdigest().upper()=='F4F4CE7354D9E65C644A8B5CE65A8366C1D79941AE8018194698158AED9F8AD0'
tree=ast.parse(SOURCE.read_text())
node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='demo_loaded')
scope={'re':re,'Path':Path};exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),'exec'),scope)
class AckTests(unittest.TestCase):
    def helper(self):return types.SimpleNamespace(demo_loaded=scope['demo_loaded'],playdemo_command=lambda d:f'playdemo "{d}"')
    def dispatch(self,initial,drained,fail_owner=False):
        tmp=tempfile.TemporaryDirectory(prefix='ack-cpu-',dir='C:/demoparser/DemoWriter/.scratch');self.addCleanup(tmp.cleanup)
        out=Path(tmp.name);events=[]
        class NC:
            def command(self,c,timeout=5):events.append(('command',c,timeout));return initial
            def drain(self,seconds):events.append(('drain',seconds));return drained
        guard_calls=0
        def owner():
            nonlocal guard_calls
            guard_calls+=1
            if fail_owner and guard_calls==2:raise ValueError('Owner changed')
        failure=None
        try:r=m.dispatch_playdemo(NC(),self.helper(),Path('C:/final.dem'),owner,out,'test',['playdemo "C:/final.dem"'])
        except Exception as e:r=None;failure=e
        return out,events,r,failure
    def test_primary_launch_uses_same_one_dispatch_bounded_receive(self):
        launch=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='cmd_launch')
        drains=[n for n in ast.walk(launch) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='drain']
        self.assertTrue(any(n.args and isinstance(n.args[0],ast.Constant) and n.args[0].value==2.0 for n in drains))
    def test_late_basename_ack_after_single_dispatch(self):
        out,e,r,ex=self.dispatch('Restarting demo...\n','Playing demo from "C:/final.dem"\n')
        self.assertIsNone(ex);self.assertEqual([x[0] for x in e],['command','drain']);self.assertEqual(e[1][1],2.0)
        self.assertTrue(json.loads((out/'test-acknowledgement.json').read_text())['basename_acknowledged'])
    def test_immediate_ack_never_drains(self):
        out,e,r,ex=self.dispatch('Playing demo from final.dem\n','unused')
        self.assertIsNone(ex);self.assertEqual(len(e),1);self.assertFalse((out/'test-drain-reply.json').exists())
    def test_wrong_basename_or_missing_ack_preserves_both_raw_replies(self):
        for late in ['Playing demo from other.dem\n','Restarting demo...\n']:
            out,e,r,ex=self.dispatch('Initial raw\n',late);self.assertIsInstance(ex,ValueError)
            self.assertEqual(len(e),2);self.assertEqual(json.loads((out/'test-initial-reply.json').read_text())['reply'],'Initial raw\n')
            self.assertEqual(json.loads((out/'test-drain-reply.json').read_text())['reply'],late)
    def test_owner_change_retains_initial_without_receive(self):
        out,e,r,ex=self.dispatch('Initial raw','late',True);self.assertIsInstance(ex,ValueError)
        self.assertEqual(len(e),1);self.assertTrue((out/'test-initial-reply.json').exists())
    def test_logged_seek_raw_precedes_actual_helper_seek_refusal(self):
        tmp=tempfile.TemporaryDirectory(prefix='seek-cpu-',dir='C:/demoparser/DemoWriter/.scratch');self.addCleanup(tmp.cleanup);out=Path(tmp.name)
        seek=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='seek_paused_tick')
        ns={'NetCon':object,'time':types.SimpleNamespace(sleep=lambda _:None),'now':lambda:'cpu'}
        exec(compile(ast.Module(body=[seek],type_ignores=[]),str(SOURCE),'exec'),ns)
        class NC:
            def command(self,c,timeout=5):return 'ACTUAL RAW '+str(c)
            def stable_tick(self,*a):self.command(['demo_marktick']);return 1550
        nc=NC();m.record_console_commands(nc,out,lambda:None)
        with self.assertRaises(SystemExit):ns['seek_paused_tick'](nc,1549)
        rows=[json.loads(p.read_text()) for p in sorted(out.glob('console-command-*.json'))]
        self.assertEqual(len(rows),4);self.assertIn('demo_goto 1549 0 1',rows[0]['commands']);self.assertTrue(all(r['reply'].startswith('ACTUAL RAW') for r in rows))
    def test_actual_full_execute_accepts_async_initial_and_post_eof_once(self):
        original=flow.Net.command
        def command(n,c,timeout):
            r=original(n,c,timeout)
            return 'Restarting demo...\n' if any(v.startswith('playdemo') for v in c) else r
        with patch.object(flow.Net,'command',command),patch.object(flow.Net,'drain',lambda n,s:'Playing demo from final.dem\n',create=True):
            r,e,ex=flow.Flow().run_flow()
        self.assertIsNone(ex);self.assertTrue(r['full_playback']['pass']);self.assertTrue(r['restart_after_eof']['fresh_restart']);self.assertEqual(len(r['snapshots']),9)
if __name__=='__main__':unittest.main(verbosity=2)
