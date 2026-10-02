"""CPU checks for the actual V5 world-census path and frozen pause helper."""
import copy,importlib.util,json,sys,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch

D=Path(__file__).resolve().parent
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
m=load(D/'read_owned_world_14188_v5.py','world_v5_tests')
flow=load(D/'test_noimage_flow_14188_v5.py','world_v5_fixture_flow')
ep_test=load(Path(m.ENGINE_PAUSE).with_name('test_engine_pause_two_pass_14188_v1.py'),'world_v5_engine_pause_cases')

class V5Acquire(unittest.TestCase):
    def acquire(self,change_second=False,initial_paused=False):
        r=ep_test.Memory()
        snap=flow.native_fixture(json.loads(json.dumps(flow.m.expected_at(2178))),95)['after']
        snap.update(world_weapons=[],hud_models=[])
        ids={};pawn_rows={};schema=json.loads(m.SCHEMA.read_text())['classes'];b=schema['C_BaseEntity']['fields'];n=schema['CGameSceneNode']['fields']
        for pawn in snap['player_pawns']:
            i=pawn['pawn'];i.update(valid=True,rtti={'name':'.?AVC_CSPlayerPawn@@'},identity=hex(int(i['entity'],0)+64));ids[i['index']]=i;pawn_rows[i['index']]=pawn
        # Construct one exact active weapon and its reciprocal owner for each fixture pawn.
        for index,i in ids.items():
            handle=0x10000+index
            weapon={'identity':{'index':handle&0x7fff,'handle':handle,'valid':True,'entity':hex(0x300000+index),
                                'rtti':{'name':'.?AVC_WeaponBase@@'},'identity':hex(0x400000+index)},
                    'econ_identity':{'classname':'CWeaponTest','designer_name':'weapon_test'},
                    'presentation':{'owner':dict(i),'scene_owner':hex(0x300000+index),
                                    'scene_model_name':'weapons/models/ssg08/ssg08.vmdl','scene_parent':'0x500000'}}
            pawn_rows[index]['active_weapon']={'index':handle&0x7fff,'handle':handle,'valid':True}
            pawn= int(i['entity'],0);scene=0x50000000+index*0x1000
            r.put(pawn+b['m_pGameSceneNode'],'Q',scene);r.put(scene+n['m_pOwner'],'Q',pawn)
            snap['world_weapons'].append(weapon)
        calls=[]
        def collect(*a,**kw):
            calls.append(1);value=copy.deepcopy(snap)
            if change_second and len(calls)==2:value['player_pawns'][0]['pawn']['name']='different'
            return value
        clockn=[0]
        def clock(*a):
            clockn[0]+=1;return {'pointer':1,'client_frame':clockn[0],'client_tick':6000,'client_time':100.0}
        context=ep_test.context()
        diag=types.SimpleNamespace(snapshot=lambda *a,**kw:{'interpolation_banks':[{'variables':{'entries':[]}}]})
        hist=types.SimpleNamespace(snapshot=lambda *a,**kw:{'measured':False})
        render=types.SimpleNamespace(snapshot=lambda *a,**kw:{'no_native_calls_or_writes':True})
        def loaded(path,name):return render if path==m.RENDER_OBJECTS else diag if path==m.READINESS else hist
        with patch.object(m.census,'stable_identity_census',side_effect=collect),\
             patch.object(m.census,'compare_stable_identity_snapshots',return_value={'verified':True}),\
             patch.object(m.census,'identity',side_effect=lambda reader,system,i,client,size:ids[i]),\
             patch.object(m.observer,'read_state',return_value={'local_current_pawn':{'observer':{'target':{'handle':ids[95]['handle']},'mode_u8':3}}}),\
             patch.object(m,'raw_component',return_value={'excluded_from_stable_admission':True}),\
             patch.object(m,'load',side_effect=loaded):
            schema=json.loads(m.SCHEMA.read_text())['classes']
            result=m.acquire(r,ep_test.CLIENT,ep_test.ENGINE,1,0x3000000,schema,95,None,298,ep_test.context,context,{'paused':initial_paused})
        return result,calls,r

    def test_actual_v5_acquire_uses_exact_two_collection_passes_and_exports_cache_surface(self):
        result,calls,reader=self.acquire(initial_paused=False)
        self.assertEqual(len(calls),2)
        self.assertTrue(result['engine_pause_two_pass']['engine_pause_qualified'])
        self.assertTrue(result['engine_pause_two_pass']['sampled_state_equal'])
        self.assertEqual(len(result['engine_pause_two_pass']['observations']),3)
        self.assertEqual(result['engine_pause_two_pass']['before'],result['engine_pause_two_pass']['after'])
        self.assertIn('initial_verified_client_clock',result)
        self.assertFalse(result['initial_verified_client_clock']['paused'])
        self.assertIn('client_frame',result['raw_clock_bracket'][0])
        self.assertIn('client_time_f32_hex',result['engine_pause_two_pass']['observations'][0]['client_before'])
        for key in ('before','after','comparison','target','raw_clock_bracket','observer_camera','observer_API_control_slot',
                    'raw_components','actor_summaries','body_observations','render_object_observations',
                    'observer_engine_pause_two_pass'):
            self.assertIn(key,result)
        self.assertIn("result['holster_cache_observations']=cache_rows",(D/'read_owned_world_14188_v5.py').read_text(encoding='utf-8'))
        self.assertFalse(reader.closed)

    def test_actual_v5_rejects_second_full_census_drift_with_raw_helper_evidence(self):
        with self.assertRaisesRegex(ValueError,'Two-pass collected state changed') as ex:
            self.acquire(change_second=True)
        evidence=ex.exception.engine_pause_two_pass_evidence
        self.assertEqual(len(evidence['observations']),3)
        self.assertFalse(evidence['acceptance'])

    def test_actual_capture_preserves_initial_paused_false_and_closes_reader(self):
        reader=ep_test.Memory();reader.handle=1
        def image_path(handle,flags,buffer,length):
            buffer.value=str(m.owned.EXE.resolve());length._obj.value=len(buffer.value);return True
        reader.k=types.SimpleNamespace(QueryFullProcessImageNameW=image_path)
        owner={'created_utc_ticks':123,'owner_token':'n14185_owner_fixture','command_line_sha256':'x'}
        modules={'client.dll':(ep_test.CLIENT,m.owned.GAME/'csgo/bin/win64/client.dll'),
                 'engine2.dll':(ep_test.ENGINE,m.owned.GAME/'bin/win64/engine2.dll')}
        reader.verified_engine2_service=lambda base:(None,55,None,None)
        reader.verified_client_clock=lambda base:({'paused':False,'client_tick':6000,'client_frame':0,'client_time':100.0},None,None)
        reader.verified_client_entity_system=lambda client,system:{'join':True,'system':system}
        def module_sha(base):
            return (modules['client.dll'][1],m.build.CLIENT_SHA256) if base==ep_test.CLIENT else (modules['engine2.dll'][1],m.build.ENGINE2_SHA256)
        reader.module_sha256=module_sha
        identity=lambda index:{'index':index,'handle':0x10000+index,'valid':True,'entity':hex(0x700000+index),
            'identity':hex(0x710000+index),'rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
        observer_state={'local_current_pawn':{'observer':{'target':{'handle':0x10000+95},'mode_u8':3}}}
        args=types.SimpleNamespace(pid=999,expected_process_start_utc_ticks=123,owner_token='n14185_owner_fixture',
            target_index=95,observer_control_index=298,expected_handle=None,observer_only=True)
        with patch.object(m.build,'Reader',return_value=reader),\
             patch.object(m.owned,'owned_process',return_value=owner),\
             patch.object(m.owned,'loaded_modules',return_value=modules),\
             patch.object(m.owned,'module_size',return_value=0x3000000),\
             patch.object(m.owned,'identity',side_effect=lambda reader,system,index,client,size:identity(index)),\
             patch.object(m.observer,'read_state',return_value=observer_state):
            result=m.capture(args)
        self.assertFalse(result['initial_verified_client_clock']['paused'])
        self.assertTrue(result['observer_engine_pause_two_pass']['engine_pause_qualified'])
        self.assertTrue(result['observer_engine_pause_two_pass']['sampled_state_equal'])
        self.assertEqual(result['schema'],'owned-world-HUD-engine-pause-census.14188.v5')
        self.assertTrue(reader.closed)

class FrozenPauseHelperCases(unittest.TestCase):
    def test_actual_frozen_helper_negative_state_pointer_tick_engine_cases(self):
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(ep_test.Tests)
        result=unittest.TestResult();suite.run(result)
        self.assertEqual(result.errors,[])
        self.assertEqual(result.failures,[])
        self.assertGreaterEqual(result.testsRun,8)

if __name__=='__main__':unittest.main(verbosity=2)
