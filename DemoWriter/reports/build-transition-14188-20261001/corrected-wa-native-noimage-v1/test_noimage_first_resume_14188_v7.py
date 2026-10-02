"""Actual production first-stage function tests. No native, sockets or staging."""
import hashlib,importlib.util,json,re,sys,tempfile,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
def load(p,name):
    s=importlib.util.spec_from_file_location(name,HERE/p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
m=load('run_corrected_combined_noimage_14188_v7.py','noimage_resume_production')
b=load('build_noimage_resume_14188_v7.py','noimage_resume_builder')
class Tests(unittest.TestCase):
    def run_case(self,paused=0,stable=0,ack_tick=0,ack_path=True,resume_marker='direct',owner_fail=False,wrong_hash=False):
        with tempfile.TemporaryDirectory(prefix='resume-first-cpu-',dir=m.SCRATCH) as td:
            out=Path(td);demo=out/'candidate.dem';demo.write_bytes(b'CPU fixture');commands=[];drains=[];checks=[]
            data={'demo_path':str(demo),'demo_sha256_pin':m.sha(demo),'paused_after_load_demo_tick':paused,'owner_token':'cpu_fresh_owner'}
            if wrong_hash:data['demo_sha256_pin']='0'*64
            class Session:
                def __init__(self):self.data=data
                def assert_owned(self):
                    checks.append('owned')
                    if owner_fail:raise ValueError('actual ownership guard failure')
            class Net:
                def stable_tick(self,*args):return stable
                def command(self,c,timeout):
                    commands.append(c)
                    if c==['demo_marktick']:return "Marked tick "+str(ack_tick)+" in '"+str(demo if ack_path else out/'foreign.dem')+"'\r\n"
                    assert c[:2]==['demo_timescale 1','demo_resume'] and len(c)==3
                    self.marker=c[2][5:]
                    if resume_marker=='direct':return self.marker+'\r\n'
                    if resume_marker=='duplicate':return self.marker+'\r\n'+self.marker+'\r\n'
                    return 'Unrelated asynchronous console line\r\n'
                def drain(self,seconds):drains.append(seconds);return self.marker+'\r\n' if resume_marker=='async' else ''
            helper=types.SimpleNamespace(playdemo_command=lambda *args:(_ for _ in ()).throw(AssertionError('first-stage playdemo forbidden')))
            error=None;result=None
            try:result=m.resume_first_load(Net(),helper,demo,Session(),out)
            except BaseException as ex:error=ex
            files={p.name:json.loads(p.read_text()) for p in out.glob('*.json')}
            return result,error,commands,drains,files,checks
    def test_actual_once_resume_fresh_tick0_filename_ack_no_playdemo(self):
        r,e,c,d,f,checks=self.run_case();self.assertIsNone(e);self.assertTrue(r['first_load_resume']);self.assertEqual(r['playdemo_dispatches'],0);self.assertEqual(r['resume_dispatches'],1);self.assertEqual(r['fresh_resume_marker_count'],1);self.assertEqual(len(c),2);self.assertFalse(any('playdemo' in x for row in c for x in row));self.assertEqual(d,[]);self.assertGreaterEqual(len(checks),5)
    def test_actual_async_receive_only_no_redispatch(self):
        r,e,c,d,f,checks=self.run_case(resume_marker='async');self.assertIsNone(e);self.assertEqual(d,[2.0]);self.assertEqual(len(c),2);self.assertEqual(len([x for x in c if 'demo_resume' in x]),1);self.assertIn('first-load-resume-drain-reply.json',f)
    def test_actual_wrong_helper_paused_cursor_refuses_before_command(self):
        for p in [1,False,0.0,None]:
            r,e,c,d,f,_=self.run_case(paused=p);self.assertIsInstance(e,ValueError);self.assertEqual(c,[])
    def test_actual_live_not_tick0_refuses_before_resume(self):
        for p in [1,False,0.0]:
            r,e,c,d,f,_=self.run_case(stable=p);self.assertIsInstance(e,ValueError);self.assertEqual(c,[])
    def test_actual_fresh_mark_tick_ack_wrong_filename_or_cursor_raw_durable(self):
        for changes in [{'ack_tick':1},{'ack_path':False}]:
            r,e,c,d,f,_=self.run_case(**changes);self.assertIsInstance(e,ValueError);self.assertEqual(c,[['demo_marktick']]);self.assertIn('first-load-fresh-tick-ack.json',f)
    def test_actual_missing_resume_ack_retains_raw_refuses_no_redispatch(self):
        r,e,c,d,f,_=self.run_case(resume_marker='missing');self.assertIsInstance(e,ValueError);self.assertEqual(len(c),2);self.assertEqual(d,[2.0]);self.assertEqual(f['first-load-resume-acknowledgement.json']['fresh_resume_marker_count'],0);self.assertIn('first-load-resume-initial-reply.json',f)
    def test_actual_duplicate_marker_refuses(self):
        r,e,c,d,f,_=self.run_case(resume_marker='duplicate');self.assertIsInstance(e,ValueError);self.assertEqual(d,[]);self.assertEqual(f['first-load-resume-acknowledgement.json']['fresh_resume_marker_count'],2)
    def test_actual_owner_or_candidate_pin_failure_no_dispatch(self):
        for changes in [{'owner_fail':True},{'wrong_hash':True}]:
            r,e,c,d,f,_=self.run_case(**changes);self.assertIsInstance(e,ValueError);self.assertEqual(c,[])
    def test_complete_additive_transform_old_v6_unchanged_rest_of_execute_identical(self):
        old=HERE/'run_corrected_combined_noimage_14188_v6.py';new=HERE/'run_corrected_combined_noimage_14188_v7.py';self.assertEqual(m.sha(old),'B59B19AA43DD31C12FB3C1CF5B006007564D9EA007B360768EFD3B0213F9CC75');self.assertEqual(b.transform(old.read_text()),new.read_text())
        marker='            samples=[];responses=[reply];eof=None;end=time.monotonic()+300';a=old.read_text();z=new.read_text();self.assertEqual(a[a.index(marker):],z[z.index(marker):]);self.assertIn("receipt['first_load_resume']=resume_first_load",z);self.assertIn("'first_load_resume':True",z)
if __name__=='__main__':unittest.main(verbosity=2)
