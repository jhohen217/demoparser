"""Production startup plus actual pinned NetCon.stable_tick, CPU only."""
import ast,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=Path('C:/Users/JIMMY/.codex/worktrees/ag2-viewer-integration/S2DVR_av/scripts/ag2-native-pose-capture.py')
def load(file,name):
    s=importlib.util.spec_from_file_location(name,HERE/file);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
m=load('run_corrected_combined_noimage_14188_v8.py','startup_v8_actual')
b=load('build_noimage_startup_14188_v8.py','startup_v8_builder')
class Clock:
    def __init__(self):self.value=0
    def monotonic(self):return self.value
    def sleep(self,t):self.value+=t
class Tests(unittest.TestCase):
    def case(self,ticks=(1,6,6,6),ack_tick=None,ack_path=True,ack_duplicate=False,helper_tick=0,marker='direct',owned_fail=False):
        with tempfile.TemporaryDirectory(dir=m.SCRATCH,prefix='startup-v8-cpu-') as d:
            out=Path(d);demo=out/'candidate.dem';demo.write_bytes(b'CPU');calls=[];observed=[];clock=Clock()
            tree=ast.parse(BASE.read_text());cls=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='NetCon');fn=next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='stable_tick')
            ns={'time':clock};exec(compile(ast.Module(body=[fn],type_ignores=[]),str(BASE),'exec'),ns)
            class Net:
                stable_tick=ns['stable_tick']
                def __init__(self):self.i=0;self.stables=[]
                def marked_tick(self,timeout):
                    clock.value+=2.5
                    t=ticks[min(self.i,len(ticks)-1)] if not callable(ticks) else ticks(self.i);self.i+=1;observed.append(t);return t
                def command(self,c,timeout):
                    calls.append(c)
                    if c==['demo_marktick']:
                        t=observed[-1] if ack_tick is None else ack_tick
                        reply="Marked tick "+str(t)+" in '"+str(demo if ack_path else out/'foreign.dem')+"'\r\n"
                        return reply* (2 if ack_duplicate else 1)
                    self.marker=c[-1][5:]
                    return self.marker+'\r\n' if marker=='direct' else self.marker+'\r\n'+self.marker+'\r\n' if marker=='duplicate' else ''
                def drain(self,seconds):calls.append(('drain',seconds));return self.marker+'\r\n' if marker=='async' else ''
            class Session:
                data={'demo_path':str(demo),'demo_sha256_pin':m.sha(demo),'paused_after_load_demo_tick':helper_tick,'owner_token':'cpu'}
                def assert_owned(self):
                    if owned_fail:raise ValueError('owner absent')
            net=Net();stable=net.stable_tick
            def recorded(reads,timeout):
                net.stables.append((reads,timeout));return stable(reads,timeout)
            net.stable_tick=recorded
            result=None;error=None
            try:result=m.resume_first_load(net,types.SimpleNamespace(),demo,Session(),out)
            except BaseException as ex:error=ex
            files={p.name:json.loads(p.read_text()) for p in out.glob('*.json')}
            return result,error,calls,observed,net.stables,files
    def test_actual_1_to_6_three_equal_settles_with20_then_unchanged_exact8(self):
        r,e,c,o,s,f=self.case();self.assertIsNone(e,repr(e));self.assertEqual(o[:4],[1,6,6,6]);self.assertEqual(s[0],(3,20));self.assertEqual(s[1:],[(3,8)]*4);self.assertEqual(r['actual_initial_tick'],6);self.assertEqual(r['helper_claimed_paused_tick'],0);self.assertEqual(r['stable_initial_cursor']['demo_tick_reads'],[6,6]);self.assertEqual(r['playdemo_dispatches'],0);self.assertEqual(len(c),2)
    def test_actual_early_range_endpoints(self):
        for t in [0,600]:
            r,e,*_=self.case(ticks=(t,));self.assertIsNone(e);self.assertEqual(r['actual_initial_tick'],t)
    def test_actual_outside_or_noninteger_cursor_before_command(self):
        for t in [-1,601,False,6.0]:
            r,e,c,o,s,f=self.case(ticks=(t,));self.assertIsInstance(e,ValueError);self.assertEqual(c,[]);self.assertIn('first-load-startup-settled.json',f)
    def test_actual_continuous_movement_times_out_without_dispatch(self):
        r,e,c,o,s,f=self.case(ticks=lambda i:i);self.assertIsInstance(e,TimeoutError);self.assertEqual(c,[]);self.assertEqual(s,[(3,20)]);self.assertGreaterEqual(len(o),7)
    def test_actual_movement_after_initial_stability_rejects(self):
        r,e,c,*_=self.case(ticks=(1,6,6,6,7,7,7));self.assertIsInstance(e,ValueError);self.assertEqual(c,[])
    def test_actual_fresh_ack_wrong_tick_path_or_duplicate_raw_retained(self):
        for change in [{'ack_tick':0},{'ack_path':False},{'ack_duplicate':True}]:
            r,e,c,o,s,f=self.case(**change);self.assertIsInstance(e,ValueError);self.assertEqual(c,[['demo_marktick']]);self.assertIn('first-load-fresh-tick-ack.json',f)
    def test_actual_resume_ack_single_async_missing_duplicate(self):
        for marker,success in [('async',True),('missing',False),('duplicate',False)]:
            r,e,c,o,s,f=self.case(marker=marker);self.assertEqual(e is None,success);self.assertEqual(len([x for x in c if isinstance(x,list) and 'demo_resume' in x]),1);self.assertIn('first-load-resume-acknowledgement.json',f)
    def test_actual_helper_metadata_type_and_owner_still_required(self):
        for change in [{'helper_tick':False},{'helper_tick':1},{'owned_fail':True}]:
            r,e,c,*_=self.case(**change);self.assertIsInstance(e,ValueError);self.assertEqual(c,[])
    def test_exact_transform_and_all_later_execute_bytes_preserved(self):
        old=HERE/'run_corrected_combined_noimage_14188_v7.py';new=HERE/'run_corrected_combined_noimage_14188_v8.py';self.assertEqual(m.sha(old),b.PARENT_SHA);self.assertEqual(b.transform(old.read_text()),new.read_text())
        marker='            samples=[];responses=[reply];eof=None;end=time.monotonic()+300';self.assertEqual(old.read_text().split(marker,1)[1],new.read_text().split(marker,1)[1])
if __name__=='__main__':unittest.main(verbosity=2)
