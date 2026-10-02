"""Execute the real V6 orchestration with external OS/process effects stubbed."""
import copy,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
D=Path(__file__).resolve().parent
def module(name,file):
    s=importlib.util.spec_from_file_location(name,D/file);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=module('flow_v6','run_corrected_combined_noimage_14188_v6.py')
old=module('flow_v4_fixture','test_noimage_flow_14188_v4.py')
pf=module('presentation_fixture','test_native_presentation_14188_v1.py')
real_load=m.load;real_sha=m.sha
def native_fixture(expected,target):
    r=pf.fixture();p=pf.m.assets()['m4s_exact_identity_branch'];r['client_module_base']=hex(pf.BASE)
    for actor in r['actor_summaries']:
        i=actor['source_pawn'];s=actor['summary'];e=expected[str(i)];w=s['active'];pawn=next(x['pawn'] for x in r['after']['player_pawns'] if x['pawn']['index']==i)
        s.update(pawn_full_handle=pawn['handle'],HUD_match_measured=True,detached_inactive_same_owner=[])
        w['rtti']='.?AVC_'+e['weapon_class'][1:]+'@@';w['econ_identity']['subclass_id']=int(e['subclass_id'])
        item=e.get('item_def_index');w['econ_identity']['item_definition_index']=int(item) if item else 40
        if e['weapon_class']=='CKnife' and i in (298,381):
            w['econ_identity']['item_definition_index']={298:516,381:519}[i];w['presentation']['scene_model_name']=pf.m.assets()['knife_variants'][str(w['econ_identity']['item_definition_index'])]['model_player']
        if e['weapon_class']=='CWeaponM4A1' and int(e['subclass_id'])==4152478990:
            w['rtti']=p['native_rtti'];w['identity']['rtti']={'name':p['native_rtti'],'vtable':hex(pf.BASE+int(p['primary_vtable_rva'],0)),'col':hex(pf.BASE+int(p['COL_rva'],0)),'object_suboffset':0}
            w['econ_identity']['item_definition_index']=60;w['presentation']['scene_model_name']=p['model_player']
        h=s['HUD_weapon_proxies_for_exact_active'][0];h['owner_econ_identity']=copy.deepcopy(w['econ_identity']);h['presentation']['scene_model_name']=w['presentation']['scene_model_name']
        if i!=target:s['HUD_weapon_proxies_for_exact_active']=[]
    selected=next(x['summary'] for x in r['actor_summaries'] if x['source_pawn']==target)
    r.update(target=copy.deepcopy(selected),observer_target_is_census_target=True,observer_camera={'local_current_pawn':{'observer':{'mode_u8':3}}})
    return r
class Flow(unittest.TestCase):
    def run_flow(self,case=None):
        with tempfile.TemporaryDirectory(prefix='v6-flow-cpu-',dir='C:/demoparser/DemoWriter/.scratch') as temp:
            tmp=Path(temp);out=tmp/'run';demo=tmp/'final.dem';demo.write_bytes(b'CPU only')
            ticks=[145,146,1315,1316,1317,1548,1549,1550,*m.WF2_TICKS,*m.HE_TICKS]
            groups=[{'seek':144,'steps':[145,146],'target':298},{'seek':1314,'steps':[1315,1316,1317],'target':143},{'seek':1547,'steps':[1548,1549,1550],'target':298},{'seek':2177,'steps':[2178,2179,2180],'target':95},{'seek':2277,'steps':[2278,2279,2280],'target':95},{'seek':2041,'steps':[2042,2043,2044,2045],'target':326},{'seek':2170,'steps':[2171,2172,2173,2174],'target':326}]
            plan={'output':str(out),'candidate':str(demo),'candidate_sha256':real_sha(demo),'pins':{},'routine_timeout_seconds':1200,'groups':groups,'source_expected':{str(t):m.expected_at(t) for t in ticks},'checkpoint_seeks':[600,2000,5200,3900,7750]}
            plan=json.loads(json.dumps(plan));pp=tmp/'plan.json';m.write(pp,plan);net=old.Net();events=[]
            class Session:
                def __init__(self,*a):self.data={'cs2_pid':1,'expected_process_start_utc_ticks':2,'owner_token':'fixture'}
                def assert_owned(self):events.append('owned')
            def seek(n,t):n.tick=t;events.append(('seek',t));return {'readbacks':[t,t]}
            helper=types.SimpleNamespace(LOOKAT=tmp/'absent1',HOOK_LOG=tmp/'absent2',HOOK_OUTPUT=tmp/'absent3',HLAE='fixture',Session=Session,NetCon=lambda *a:net,seek_paused_tick=seek,playdemo_command=lambda d:'playdemo "final.dem"',demo_loaded=lambda text,d:'Playing demo from final.dem' in text)
            wrapper=types.SimpleNamespace(load_helper=lambda:helper)
            utility=types.SimpleNamespace(graceful_release=lambda *a,**kw:events.append('gentle_cleanup') or {'restored':True})
            def process(argv,**kw):
                if 'launch' in argv:m.write(out/'session.json',{'cpu_fixture':True})
                if '--output' in argv:
                    path=Path(argv[argv.index('--output')+1]);target=int(argv[argv.index('--target-index')+1])
                    if '--observer-only' in argv:
                        h=32768+target;r=old.f.observation(3,h);r['desired_target_identity']['handle']=h
                    else:
                        r=native_fixture(plan['source_expected'][str(net.tick)],target)
                        if case=='bad_model':r['actor_summaries'][0]['summary']['active']['presentation']['scene_model_name']=''
                        if case=='direct_a8' and path.name=='direct-seek-1549.json':
                            for row in r['render_object_observations']:row['observation']['after']['combined_nonzero']=False;row['observation']['after']['plusa8_u8']=0
                        if case=='wrong_ursus' and path.name=='selected-knife-381-1549.json':r['target']['active']['econ_identity']['item_definition_index']=516
                        if case=='wrong_m4s' and net.tick==2178:
                            w=r['actor_summaries'][0]['summary']['active'];w['econ_identity']['item_definition_index']=16
                        if case=='wrong_he' and net.tick==2043:
                            w=next(x['summary']['active'] for x in r['actor_summaries'] if x['source_pawn']==326);w['rtti']='.?AVC_Knife@@';w['econ_identity']['subclass_id']=294910436
                        if case=='bad_he_hud' and net.tick==2172:
                            s=next(x['summary'] for x in r['actor_summaries'] if x['source_pawn']==326);s['HUD_weapon_proxies_for_exact_active'][0]['presentation']['scene_model_name']='wrong_weapon_model'
                        events.append(('snapshot',net.tick,target));m.write(path,r);return types.SimpleNamespace(returncode=0,stdout='',stderr='')
                    m.write(path,r)
                if '-Output' in argv:
                    path=Path(argv[argv.index('-Output')+1]);m.write(path,{'occupancy_and_known_baselines_clear':True,'apps':[],'ports':[],'baselines':[{'matches':True}],'latest_all_nvidia_provider_event':{'id':153,'record_id':76139}})
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            def loaded(path,name):
                if path==m.OWNED:return wrapper
                if path==m.CLOSURE:return utility
                return real_load(path,name)
            with patch.object(m,'prepare',return_value=plan),patch.object(m,'load',side_effect=loaded),patch.object(m.subprocess,'run',side_effect=process),patch.object(m.C,'WinDLL',return_value=old.Kernel()),patch.object(m.time,'sleep'),patch.object(m,'sha',side_effect=lambda p:m.CLOSURE_SHA if Path(p)==m.CLOSURE else real_sha(p)):
                failure=None
                try:m.execute(pp,real_sha(pp))
                except Exception as ex:failure=ex
            if not (out/'validation-receipt.json').exists():raise RuntimeError('Before receipt: '+repr(failure))
            return json.loads((out/'validation-receipt.json').read_text()),events,failure
    def test_real_fullflow_preserves9base_plus6WF2_plus_selected381(self):
        r,e,ex=self.run_flow();self.assertIsNone(ex);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertTrue(r['presentation_verdict']['pass']);self.assertEqual(r['presentation_verdict']['snapshot_count'],24)
        self.assertEqual([x['tick'] for x in r['snapshots']],[145,146,1315,1316,1317,1549,1548,1549,1550]);self.assertEqual([x['tick'] for x in r['extra_wf2_snapshots']],m.WF2_TICKS);self.assertEqual(r['selected_knife_snapshot']['target'],381)
        self.assertEqual([x['tick'] for x in r['extra_he_snapshots']],m.HE_TICKS);self.assertTrue(all(x['target']==326 for x in r['extra_he_snapshots']))
        seq=[x for x in e if isinstance(x,tuple)];a=seq.index(('snapshot',1549,298));self.assertEqual(seq[a+1],('snapshot',1549,381));self.assertEqual(seq[a+2],('seek',1547));self.assertFalse(r['acceptance'])
    def test_direct_paused_A8_failure_is_retained_despite_warm_success(self):
        r,e,ex=self.run_flow('direct_a8');self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertEqual(len(r['snapshots']),9);self.assertEqual(len(r['extra_wf2_snapshots']),6);self.assertEqual(len(r['extra_he_snapshots']),8);self.assertFalse(r['presentation_verdict']['pass']);self.assertEqual(len(r['presentation_verdict']['failed']),1);self.assertTrue(r['presentation_verdict']['failed'][0]['path'].endswith('direct-seek-1549.json'))
    def test_wrong_ursus_identity_stops_and_still_normal_closes(self):
        r,e,ex=self.run_flow('wrong_ursus');self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertIn('selected_knife_snapshot',r);self.assertNotIn('extra_wf2_snapshots',r)
    def test_wrong_M4S_native_item_refuses_exact_branch(self):
        r,e,ex=self.run_flow('wrong_m4s');self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertEqual(len(r['extra_wf2_snapshots']),1);self.assertFalse(r['extra_wf2_snapshots'][0]['checks']['pass'])
    def test_numeric_failure_retains_raw_and_closes(self):
        r,e,ex=self.run_flow('bad_model');self.assertIsInstance(ex,ValueError);self.assertEqual(len(r['snapshots']),1);self.assertTrue(r['closed']);self.assertIn('gentle_cleanup',e)
    def test_real_wrong_HE_selection_is_rejected_with_normal_cleanup(self):
        r,e,ex=self.run_flow('wrong_he');self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertTrue(r['post_host_clear']);self.assertEqual([x['tick'] for x in r['extra_he_snapshots']],[2042,2043]);self.assertFalse(r['extra_he_snapshots'][-1]['checks']['pass']);self.assertIn('gentle_cleanup',e)
    def test_wrong_HE_HUD_model_is_retained_and_fails_after_all24_reads(self):
        r,e,ex=self.run_flow('bad_he_hud');self.assertIsInstance(ex,ValueError);self.assertTrue(r['closed']);self.assertEqual(r['presentation_verdict']['snapshot_count'],24);self.assertFalse(r['presentation_verdict']['pass']);self.assertEqual(r['presentation_verdict']['failed'][0]['tick'],2172)
    def test_full_original_source_contains_both_HE_generations(self):
        for t in (2043,2172):
            r=m.expected_at(t)[326];self.assertEqual(r['weapon_class'],'CHEGrenade');self.assertEqual(int(r['handle']),10781227);self.assertEqual(int(r['subclass_id']),275615371)
if __name__=='__main__':unittest.main(verbosity=2)
