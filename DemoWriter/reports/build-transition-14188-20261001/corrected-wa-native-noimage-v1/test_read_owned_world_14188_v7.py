"""CPU checks for the actual V6 world-census path and frozen pause helper."""
import copy,importlib.util,json,struct,sys,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch

D=Path(__file__).resolve().parent
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
m=load(D/'read_owned_world_14188_v7.py','world_v6_tests')
flow=load(D/'test_noimage_flow_14188_v5.py','world_v6_fixture_flow')
ep_test=load(Path(m.ENGINE_PAUSE).with_name('test_engine_pause_two_pass_14188_v1.py'),'world_v6_engine_pause_cases')
cache_test=load(D/'test_weapon_holster_cache_14188_v2.py','world_v6_cache_fixtures')

class V6Acquire(unittest.TestCase):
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

    def test_actual_v6_acquire_uses_exact_two_collection_passes_and_exports_cache_surface(self):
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
        source=(D/'read_owned_world_14188_v7.py').read_text(encoding='utf-8')
        self.assertIn('result.update(observe_holster_cache(',source)
        self.assertIn('read_weapon_holster_cache_14188_v3 as cache',source)
        self.assertFalse(reader.closed)

    def test_actual_v6_rejects_second_full_census_drift_with_raw_helper_evidence(self):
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
        self.assertEqual(result['schema'],'owned-world-HUD-engine-pause-census.14188.v7')
        self.assertTrue(reader.closed)

class FrozenPauseHelperCases(unittest.TestCase):
    def test_actual_frozen_helper_negative_state_pointer_tick_engine_cases(self):
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(ep_test.Tests)
        result=unittest.TestResult();suite.run(result)
        self.assertEqual(result.errors,[])
        self.assertEqual(result.failures,[])
        self.assertGreaterEqual(result.testsRun,8)

class V6CacheIntegration(unittest.TestCase):
    def test_actual_world_cache_integration_uses_fresh_rows_and_shared_engine_brackets(self):
        class AuditMemory(ep_test.Memory):
            def read(self,address,size):
                try:return super().read(address,size)
                except KeyError:return bytes(size)
            def value(self,address,fmt):return struct.unpack('<'+fmt,self.read(address,struct.calcsize('<'+fmt)))[0]
            def string(self,address):return 'weapons/models/awp/awp.vmdl' if address==0x60000 else ''
        r=AuditMemory();item={'valid':True,'index':190,'handle':0x100be,'entity':'0x20000','identity':'0x21000',
            'rtti':{'name':'.?AVC_WeaponAWP@@'}}
        r.memory.update({0x21b80+i:b for i,b in enumerate(cache_test.make_raw())})
        owner={'valid':True,'index':95,'handle':0x1005f,'entity':'0x30000','identity':'0x31000',
            'rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
        schema=json.loads(m.SCHEMA.read_text())['classes'];basefields=schema['C_BaseEntity']['fields'];scene_fields=schema['CGameSceneNode']['fields']
        parentfields=schema['CGameSceneNodeHandle']['fields']
        r.put(0x20000+basefields['m_pGameSceneNode'],'Q',0x30000);r.put(0x20000+basefields['m_hOwnerEntity'],'I',owner['handle'])
        r.put(0x20000+basefields['m_pRenderComponent'],'Q',0x40000)
        r.put(0x30000+scene_fields['m_pOwner'],'Q',0x20000);r.put(0x30000+scene_fields['m_pParent'],'Q',0x50000)
        r.put(0x30000+0x1e8,'Q',0x60000)
        parentaddr=0x30000+scene_fields['m_hParent'];r.put(parentaddr+parentfields['m_hOwner'],'I',owner['handle'])
        r.put(parentaddr+parentfields['m_name'],'I',7)
        presentation=None
        row={'identity':item,'presentation':presentation}
        base=ep_test.context();base['entity_system_join']={'join':True,'system':'0x50000'}
        fresh=lambda:copy.deepcopy(base)
        collected=m.pause_two_pass.collect_two_pass(r,ep_test.CLIENT,ep_test.ENGINE,lambda:{'world':'stable'},fresh,base)
        result={'raw_clock_bracket':[collected['observations'][0]['client_before']],
            'engine_pause_two_pass':collected,'observer_engine_pause_two_pass':collected}
        ancestry=types.SimpleNamespace(ancestry=lambda *a:['.?AVC_CSWeaponBase@@',item['rtti']['name']])
        with patch.object(m.census,'resolve',side_effect=lambda reader,system,h,client,size:owner if h==owner['handle'] else None):
            actual_audit=m.census.stable_world_weapon_audit(r,item,item['rtti']['name'],0x50000,ep_test.CLIENT,0x3000000,
                schema,client_sha=m.build.CLIENT_SHA256,include_selected_binding=False)
        presentation=actual_audit['presentation'];row['presentation']=presentation
        result['target']={'active':row,'inactive_same_owner':[]}
        with patch.object(m,'load',return_value=ancestry),\
             patch.object(m.census,'identity',side_effect=lambda reader,system,index,client,size:item),\
             patch.object(m.census,'resolve',side_effect=lambda reader,system,h,client,size:owner if h==owner['handle'] else None):
            output=m.observe_holster_cache(r,ep_test.CLIENT,ep_test.ENGINE,0x50000,0x3000000,schema,result,fresh,base)
        self.assertEqual(len(output['holster_cache_observations']),1)
        observation=output['holster_cache_observations'][0]['cache_two_pass']
        self.assertEqual(observation['exact_cache_sample_count'],2)
        self.assertTrue(output['holster_cache_observations'][0]['raw_equal'])
        self.assertEqual(observation['before']['context_before']['weapon_context']['owner']['handle'],owner['handle'])
        row['presentation']['scene_parent']='0xDEAD'
        with patch.object(m,'load',return_value=ancestry),\
             patch.object(m.census,'identity',side_effect=lambda reader,system,index,client,size:item),\
             patch.object(m.census,'resolve',side_effect=lambda reader,system,h,client,size:owner if h==owner['handle'] else None):
            with self.assertRaisesRegex(ValueError,'scene-parent pointer differs') as ex:
                m.observe_holster_cache(r,ep_test.CLIENT,ep_test.ENGINE,0x50000,0x3000000,schema,result,fresh,base)
        failure=ex.exception.holster_cache_raw_evidence['fresh_context_failure']
        self.assertIn('fresh_weapon_audit',failure)
        self.assertEqual(failure['world_row']['presentation']['scene_parent'],'0xDEAD')

    def test_world_cache_engine_join_failure_retains_completed_cache_proof(self):
        r=ep_test.Memory();item={'valid':True,'index':190,'handle':0x100be,'entity':'0x20000','identity':'0x21000',
            'rtti':{'name':'.?AVC_WeaponAWP@@'}}
        r.memory.update({0x21b80+i:b for i,b in enumerate(cache_test.make_raw())})
        owner={'valid':True,'index':95,'handle':0x1005f,'entity':'0x30000','identity':'0x31000','rtti':{'name':'.?AVC_CSPlayerPawn@@'}}
        presentation={'owner':owner,'owner_handle_raw':owner['handle'],'scene_owner':'0x20000','scene_parent':'0x50000',
            'scene_parent_handle':owner['handle'],'scene_parent_name_raw_u32':7,'scene_parent_first_word_legacy_u32':owner['handle'],
            'scene_parent_read_contract':'typed owner; raw word only','scene_model_name':'weapons/models/awp/awp.vmdl'}
        row={'identity':item,'presentation':presentation};base=ep_test.context();base['entity_system_join']={'join':True,'system':'0x50000'}
        context_reader=lambda:copy.deepcopy(base)
        collected=m.pause_two_pass.collect_two_pass(r,ep_test.CLIENT,ep_test.ENGINE,lambda:{'world':'stable'},lambda:copy.deepcopy(base),base)
        changed=copy.deepcopy(collected);changed['observations'][0]['engine']['playbackFields']['fraction_f32']=.5
        result={'raw_clock_bracket':[collected['observations'][0]['client_before']],'engine_pause_two_pass':changed,
            'observer_engine_pause_two_pass':collected,'target':{'active':row,'inactive_same_owner':[]}}
        ancestry=types.SimpleNamespace(ancestry=lambda *a:['.?AVC_CSWeaponBase@@',item['rtti']['name']])
        with patch.object(m,'load',return_value=ancestry),patch.object(m.census,'identity',side_effect=lambda *a:item),\
             patch.object(m.census,'stable_world_weapon_audit',return_value={'presentation':presentation}):
            with self.assertRaisesRegex(ValueError,'World, observer, and holster-cache') as ex:
                m.observe_holster_cache(r,ep_test.CLIENT,ep_test.ENGINE,0x50000,0x3000000,{},result,context_reader,base)
        evidence=ex.exception.holster_cache_raw_evidence
        self.assertFalse(evidence['acceptance'])
        self.assertEqual(evidence['cache_observation']['before']['raw_length'],65)

    def test_failure_sidecar_keeps_raw_cache_evidence_and_original_error(self):
        import tempfile,json,io
        from contextlib import redirect_stderr
        error=ValueError('cache changed');error.holster_cache_raw_evidence={'samples':[{'raw_hex':'abcd'}]}
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            output=Path(td)/'capture.json';sidecar=m.write_failure_sidecar(output,error)
            data=json.loads(sidecar.read_text(encoding='utf-8'))
            with self.assertRaises(ValueError):m.write_failure_sidecar(output,error)
        self.assertEqual(data['error']['message'],'cache changed')
        self.assertEqual(data['holster_cache_raw_evidence']['samples'][0]['raw_hex'],'abcd')
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            output=Path(td)/'capture.json';persist_error=ValueError('original world failure')
            persist_error.holster_cache_raw_evidence={'samples':[{'raw_hex':'abcd'}]}
            stream=io.StringIO()
            with patch.object(m.failure_tools,'save_failure',side_effect=OSError('disk full')),redirect_stderr(stream):
                m.write_failure_sidecar(output,persist_error)
            self.assertIn('Failure-evidence retention error',stream.getvalue())
            self.assertEqual(str(persist_error),'original world failure')
            self.assertEqual(persist_error.failure_evidence_persist_error['type'],'OSError')

    def test_output_preflight_uses_exact_safe_scratch_contract(self):
        import tempfile
        with tempfile.TemporaryDirectory(dir=m.ROOT/'.scratch') as td:
            good=Path(td)/'good.json';self.assertEqual(m.failure_tools.safe_output(good),good.with_name('good.json.failure.json'))
            existing=Path(td)/'exists.json';existing.touch()
            with self.assertRaises(ValueError):m.failure_tools.safe_output(existing)
            with self.assertRaises(ValueError):m.failure_tools.safe_output(Path(td).parent/'outside.json')


class DiagnosticExternalClocks(unittest.TestCase):
    def clocks(self):
        return [{'pointer':0x10000,'client_frame':i,'client_tick':6000+i,'client_time':100.0,'client_time_f32_hex':struct.pack('<f',100.0).hex()} for i in range(3)]
    def test_external_tick_drift_stays_raw_and_original_guard_refusal_reported(self):
        clocks=self.clocks();result=m.validate_external_clocks(clocks)
        self.assertEqual(result['raw_samples'],clocks)
        self.assertTrue(result['original_client_pointer_tick_guard_would_reject'])
        self.assertFalse(result['external_clock_phase_qualified'])
        self.assertFalse(result['original_guard_executed'])
    def test_pointer_nonfinite_bits_types_and_frame_regression_rejected(self):
        for key,value in [('pointer',0x20000),('client_time',float('nan')),('client_time_f32_hex','00000000'),('client_tick',True),('client_frame',-1)]:
            clocks=self.clocks();clocks[1][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):m.validate_external_clocks(clocks)
if __name__=='__main__':unittest.main(verbosity=2)
