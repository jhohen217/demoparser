import sys,types,copy,unittest,json,tempfile,importlib.util
from pathlib import Path
from unittest.mock import patch
P=Path(__file__).with_name('run_corrected_combined_noimage_14188_v3.py')
s=importlib.util.spec_from_file_location('flow_adapter',P);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
s=importlib.util.spec_from_file_location('controls',P.with_name('test_noimage_control_14188_v3.py'));f=importlib.util.module_from_spec(s);s.loader.exec_module(f)

class Kernel:
    def __init__(self):
        self.OpenProcess=lambda *a:123
        def exitcode(h,p):p._obj.value=0;return 1
        self.GetExitCodeProcess=exitcode;self.CloseHandle=lambda *a:1
class Net:
    def __init__(self,*a):self.tick=0;self.samples=iter([0,600,1200,1800,2500,3300,4200,5100,6000,7000,7800,None]);self.finished=False;self.restart=False;self.events=[]
    def connect(self):pass
    def close(self):self.events.append('net_close')
    def stable_tick(self,*a):return self.tick
    def command(self,c,timeout):
        self.events.append(c)
        if c==['demo_marktick']:
            if self.restart:self.tick=2;return 'Marked tick 2 in demo'
            t=next(self.samples)
            if t is None:self.finished=True;return 'Demo playback finished at end'
            self.tick=t;return f'Marked tick {t} in demo'
        if c==['demo_step_tick 1']:self.tick+=1
        if c[0].startswith('playdemo') and self.finished:self.restart=True
        return 'Playing demo from final.dem'
class Flow(unittest.TestCase):
    def run_flow(self,bad_model=False,post_query_error=False):
        with tempfile.TemporaryDirectory(prefix='validator-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as tmp:
            out=Path(tmp)/'run';demo=Path(tmp)/'final.dem';demo.write_bytes(b'cpu fixture')
            ticks=[145,146,1315,1316,1317,1549,1548,1549,1550]
            plan={'output':str(out),'candidate':str(demo),'candidate_sha256':m.sha(demo),'pins':{},'routine_timeout_seconds':1200,'groups':[{'seek':144,'steps':[145,146],'target':298},{'seek':1314,'steps':[1315,1316,1317],'target':143},{'seek':1547,'steps':[1548,1549,1550],'target':298}], 'source_expected':{str(t):m.expected_at(t) for t in ticks},'checkpoint_seeks':[600,2000,5200,3900,7750]}
            plan=json.loads(json.dumps(plan));pp=Path(tmp)/'plan.json';m.write(pp,plan)
            net=Net();events=[];post=0
            class Session:
                def __init__(self,*a):self.data={'cs2_pid':1,'expected_process_start_utc_ticks':2,'owner_token':'fixture'}
                def assert_owned(self):events.append('owned')
            def seek(n,t):n.tick=t;events.append(('seek',t));return {'readbacks':[t,t]}
            helper=types.SimpleNamespace(LOOKAT=Path(tmp)/'absent1',HOOK_LOG=Path(tmp)/'absent2',HOOK_OUTPUT=Path(tmp)/'absent3',HLAE='fixture',Session=Session,NetCon=lambda *a:net,seek_paused_tick=seek,playdemo_command=lambda d:'playdemo "final.dem"',demo_loaded=lambda text,d:'Playing demo from final.dem' in text)
            wrapper=types.SimpleNamespace(load_helper=lambda:helper)
            def closure(*a,**kw):events.append('gentle_cleanup');return {'restored':True}
            utility=types.SimpleNamespace(graceful_release=closure)
            def process(argv,**kw):
                nonlocal post
                if 'launch' in argv:m.write(out/'session.json',{'cpu_fixture':True})
                if '--output' in argv:
                    path=Path(argv[argv.index('--output')+1]);target=int(argv[argv.index('--target-index')+1])
                    if '--observer-only' in argv:
                        handle=32768+target;r=f.observation(3,handle);r['desired_target_identity']['handle']=handle
                    else:
                        expected=plan['source_expected'][str(net.tick)];r,_=f.numeric_fixture()
                        for actor in r['actor_summaries']:
                            e=expected[str(actor['source_pawn'])];w=actor['summary']['active'];w['rtti']='.?AVC_'+e['weapon_class'][1:]+'@@';w['econ_identity']['subclass_id']=int(e['subclass_id'])
                            if actor['source_pawn'] in (298,381) and e['weapon_class']=='CKnife':w['econ_identity']['item_definition_index']={298:516,381:519}[actor['source_pawn']]
                        r.update(observer_target_is_census_target=True,observer_camera={'local_current_pawn':{'observer':{'mode_u8':3}}},target={'HUD_match_measured':True})
                        if bad_model:r['actor_summaries'][0]['summary']['active']['presentation']['scene_model_name']=''
                        events.append(('snapshot',net.tick))
                    m.write(path,r)
                if '-Output' in argv:
                    path=Path(argv[argv.index('-Output')+1])
                    state={'occupancy_and_known_baselines_clear':True,'apps':[],'ports':[],'baselines':[{'matches':True}],'latest_all_nvidia_provider_event':{'id':153,'record_id':76139}}
                    if path.name.startswith('post-host'):
                        post+=1
                        if post==1:state.update(occupancy_and_known_baselines_clear=False,ports=[{'OwningProcess':0,'State':11}])
                        if post_query_error and post==2:raise RuntimeError('query fixture failure')
                    m.write(path,state)
                    return types.SimpleNamespace(returncode=0 if state['occupancy_and_known_baselines_clear'] else 1,stdout='',stderr='')
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            def loaded(path,name):return wrapper if path==m.OWNED else utility
            with patch.object(m,'prepare',return_value=plan),patch.object(m,'load',side_effect=loaded),patch.object(m.subprocess,'run',side_effect=process),patch.object(m.C,'WinDLL',return_value=Kernel()),patch.object(m.time,'sleep'),patch.object(m,'sha',side_effect=lambda p: m.CLOSURE_SHA if Path(p)==m.CLOSURE else f.m.sha(p)):
                failure=None
                try:m.execute(pp,f.m.sha(pp))
                except Exception as ex:failure=ex
            if not (out/'validation-receipt.json').exists():raise RuntimeError('Production pre-receipt failure: '+repr(failure))
            r=json.loads((out/'validation-receipt.json').read_text())
            return r,events,failure
    def test_actual_flow_full_seeks_then_ordinary_all10_and_state11_drain(self):
        r,e,ex=self.run_flow();self.assertIsNone(ex);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual(len(r['snapshots']),9);self.assertEqual(len(r['post_host_census_samples']),2)
        seq=[x for x in e if isinstance(x,tuple)];self.assertEqual(seq[:5],[('seek',600),('seek',2000),('seek',5200),('seek',3900),('seek',7750)])
        self.assertEqual([x[1] for x in seq if x[0]=='snapshot'],[145,146,1315,1316,1317,1549,1548,1549,1550]);self.assertTrue(r['full_playback']['pass']);self.assertEqual(r['direct_seek_control']['ordinary_steps_between_seek_and_read'],0);self.assertEqual(r['same_tick_seek_vs_ordinary']['source_tick_shift'],0)
    def test_actual_numeric_failure_retains_snapshot_and_still_gently_closes(self):
        r,e,ex=self.run_flow(bad_model=True);self.assertIsInstance(ex,ValueError);self.assertEqual(len(r['snapshots']),1);self.assertFalse(r['snapshots'][0]['checks']['pass']);self.assertIn('gentle_cleanup',e);self.assertTrue(r['closed'])
    def test_actual_later_census_query_failure_retains_prior_nonclear(self):
        r,e,ex=self.run_flow(post_query_error=True);self.assertIsInstance(ex,ValueError);self.assertEqual(len(r['post_host_census_samples']),1);self.assertEqual(r['post_host_census_samples'][0]['report']['ports'][0]['State'],11);self.assertIn('post_host_failure',r)

if __name__=='__main__':unittest.main(verbosity=2)
