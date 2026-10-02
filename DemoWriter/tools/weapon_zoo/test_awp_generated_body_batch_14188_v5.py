import copy
import importlib.util
import json
import unittest
from unittest.mock import patch
import types
import ctypes
import tempfile
import hashlib
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / 'tools/weapon_zoo/run_awp_generated_body_batch_14188_v5.py'
CONTRACT = ROOT / 'reports/build-transition-14188-20261001/systemic-generated-body-mapping-cpu-v1/ten-actor-native-contract-v1.json'

spec = importlib.util.spec_from_file_location('generated_body_batch_under_test', RUNNER)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
contract = json.loads(CONTRACT.read_text(encoding='utf-8'))
from tools.weapon_zoo.test_generated_body_batch_restore_14188_v1 import raw_fixture as actual_reader_fixture
from tools.weapon_zoo import qualify_generated_body_zero_restore_14188_v2 as zero_qualifier

class Session:
    data = {'cs2_pid': 1234, 'expected_process_start_utc_ticks': 987654321, 'owner_token': 'n14185_owner_fixture'}

def fixture_raw():
    actors = contract['actors']
    rows = []
    for actor in actors:
        entity = actor['entity']
        entity_text = hex(entity)
        handle = actor['full_handle']
        row = {
            'entity': entity, 'class_id': actor['class_id'], 'serial': actor['serial'],
            'full_handle': handle, 'identity': {'valid': True, 'handle': handle, 'entity': entity_text},
            'model': actor['model'], 'body_component_rtti': {'object_suboffset': 0},
            'scene_rtti': {'object_suboffset': 0}, 'scene_owner': entity_text, 'scene_parent': '0x0',
            'manifest_bone_count': actor['manifest_bone_count'], 'skeleton_buffer_read': False,
            'm_angRotation_raw_hex': '000000000000000000000000',
            'model_state_root_offsets_raw_hex': '000000000000000000000000',
            'root_offset_reset_serial_raw_hex': '00000000',
        }
        rows.append(row)
    return {
        'schema': 'owned-generated-body-state-batch.14188.v1',
        'acceptance': False, 'physical_acceptance': False,
        'native_function_calls': 0, 'process_memory_writes': 0, 'images': 0,
        'candidate_sha256': module.CANDIDATE_SHA, 'contract_sha256': module.BATCH_CONTRACT_SHA,
        'public_tick': None,
        'process': {'pid': 1234, 'created_utc_ticks': 987654321, 'owner_token': 'n14185_owner_fixture'},
        'engine_pause_two_pass': {'two_pass_equal': True, 'sampled_state_equal': True,
                                  'engine_pause_qualified': True},
        'before': rows, 'after': copy.deepcopy(rows),
    }

class GeneratedBodyBatchTests(unittest.TestCase):
    def test_2548_recovery_uses_measured_cursor_once_and_requires_exact_endpoint(self):
        events=[]
        class FakeSession:
            def assert_owned(self): events.append(('owner',))
        class FakeNC:
            def __init__(self, endpoint): self.endpoint=iter(endpoint); self.commands=[]; self.stable_calls=0
            def command(self, commands, timeout=5):
                events.append(('command', list(commands)))
                self.commands.append(list(commands))
                return 'fresh bounded command acknowledgement'
            def stable_tick(self, reads, timeout):
                events.append(('stable', reads, timeout))
                self.stable_calls += 1
                if self.stable_calls <= 4: return 7750
                if self.stable_calls <= 8: return 2502
                return 2548
            def marked_tick(self, timeout=5):
                events.append(('mark', timeout))
                return next(self.endpoint)
        class FakePose:
            class Passive:
                @staticmethod
                def record_console_commands(*args): events.append(('record',))
            passive_query=Passive()
        class FakeStartup:
            @staticmethod
            def pause_first_load(*args): events.append(('startup',)); return {'observed':True}
        class FakeHelper:
            @staticmethod
            def seek_paused_tick(nc, tick):
                events.append(('seek', tick))
                if tick == 2548:
                    raise TimeoutError('paused seek to demo tick 2548 exceeded 20s during exact target wait')
                return {'demo_tick':tick}
        endpoint=[2547,2548,2548,2548,2548,2548]
        nc=FakeNC(endpoint)
        case=module.body_cases()[1]
        with patch.object(module.time,'sleep',return_value=None):
            row=module.initialize_body_case_cursor(case,Path(case['candidate']),Path('.'),nc,FakeHelper(),
                                                    FakeSession(),FakePose(),FakeStartup())
        self.assertEqual(row['bounded_recovery']['current_cursor_tick'],2502)
        self.assertEqual(row['bounded_recovery']['step_argument'],45)
        self.assertEqual(row['bounded_recovery']['endpoint_target_stable_reads'],5)
        self.assertFalse(row['bounded_recovery']['public_tick_advance_assumed_from_argument'])
        self.assertEqual(sum(c==['demo_step_tick 45'] for c in nc.commands),1)
        self.assertLess(events.index(('command',['demo_timescale 1'])), events.index(('seek',7750)))
        self.assertLess(events.index(('seek',7750)), events.index(('seek',2548)))
        self.assertLess(events.index(('seek',2548)), events.index(('command',['demo_step_tick 45'])))

    def test_2548_recovery_rejects_stale_or_boolean_current_cursor_before_step(self):
        class FakeSession:
            def assert_owned(self): pass
        class FakeNC:
            def __init__(self, current): self.current=current; self.commands=[]; self.stable_calls=0
            def command(self, commands, timeout=5): self.commands.append(list(commands)); return 'ack'
            def stable_tick(self, reads, timeout):
                self.stable_calls+=1
                return 7750 if self.stable_calls<=4 else self.current
            def marked_tick(self, timeout=5): return 2548
        class FakePose:
            class Passive:
                @staticmethod
                def record_console_commands(*args): pass
            passive_query=Passive()
        class FakeStartup:
            @staticmethod
            def pause_first_load(*args): return {'observed':True}
        class FakeHelper:
            @staticmethod
            def seek_paused_tick(nc, tick):
                if tick==2548: raise TimeoutError('paused seek to demo tick 2548 exceeded 20s during exact target wait')
                return {'demo_tick':tick}
        for stale in (2501, True):
            nc=FakeNC(stale)
            with self.subTest(stale=stale), patch.object(module.time,'sleep',return_value=None):
                with self.assertRaises(ValueError):
                    module.initialize_body_case_cursor(module.body_cases()[1],module.CANDIDATE,Path('.'),nc,
                                                        FakeHelper(),FakeSession(),FakePose(),FakeStartup())
            self.assertFalse(any(c and c[0].startswith('demo_step_tick') for c in nc.commands))

    def test_2548_recovery_rejects_endpoint_overshoot_without_retry(self):
        class FakeSession:
            def assert_owned(self): pass
        class FakeNC:
            def __init__(self): self.commands=[]; self.stable_calls=0
            def command(self, commands, timeout=5): self.commands.append(list(commands)); return 'ack'
            def stable_tick(self, reads, timeout):
                self.stable_calls+=1
                if self.stable_calls<=4: return 7750
                if self.stable_calls<=8: return 2502
                return 2548
            def marked_tick(self, timeout=5): return 2549
        class FakePose:
            class Passive:
                @staticmethod
                def record_console_commands(*args): pass
            passive_query=Passive()
        class FakeStartup:
            @staticmethod
            def pause_first_load(*args): return {'observed':True}
        class FakeHelper:
            @staticmethod
            def seek_paused_tick(nc, tick):
                if tick==2548: raise TimeoutError('paused seek to demo tick 2548 exceeded 20s during exact target wait')
                return {'demo_tick':tick}
        nc=FakeNC()
        with patch.object(module.time,'sleep',return_value=None):
            with self.assertRaisesRegex(ValueError,'outside \\[2502, 2548\\]'):
                module.initialize_body_case_cursor(module.body_cases()[1],module.CANDIDATE,Path('.'),nc,
                                                    FakeHelper(),FakeSession(),FakePose(),FakeStartup())
        self.assertEqual(sum(c==['demo_step_tick 45'] for c in nc.commands),1)

    def test_positive_typed_two_pass_scalar_contract(self):
        result = module.validate_body(fixture_raw(), module.body_cases()[0], Session())
        self.assertEqual(result['actor_count'], 10)
        self.assertIsNone(result['reader_public_tick'])
        self.assertFalse(result['scope'].find('no pose') < 0)

    def test_rejects_boolean_identity_values(self):
        raw = fixture_raw(); raw['before'][0]['full_handle'] = True; raw['after'][0]['full_handle'] = True
        with self.assertRaises(ValueError):
            module.validate_body(raw, module.body_cases()[0], Session())

    def test_rejects_mismatched_two_pass_state(self):
        raw = fixture_raw(); raw['after'][0]['m_angRotation_raw_hex'] = '010000000000000000000000'
        with self.assertRaises(ValueError):
            module.validate_body(raw, module.body_cases()[0], Session())

    def test_rejects_invalid_native_identity_and_parent(self):
        for field, value in [('valid', False), ('handle', 1)]:
            raw = fixture_raw(); raw['before'][0]['identity'][field] = value; raw['after'] = copy.deepcopy(raw['before'])
            with self.assertRaises(ValueError):
                module.validate_body(raw, module.body_cases()[0], Session())
        raw = fixture_raw(); raw['before'][0]['scene_parent'] = '0x1'; raw['after'] = copy.deepcopy(raw['before'])
        with self.assertRaises(ValueError):
            module.validate_body(raw, module.body_cases()[0], Session())

    def test_rejects_wrong_tick_candidate_or_reader_clock_inference(self):
        case = dict(module.body_cases()[0]); case['public_tick'] = 1702
        with self.assertRaises(ValueError): module.validate_body(fixture_raw(), case, Session())
        raw = fixture_raw(); raw['public_tick'] = 1548
        with self.assertRaises(ValueError): module.validate_body(raw, module.body_cases()[0], Session())

    def test_plan_reconstructs_without_creating_output_root(self):
        output = ROOT / '.scratch/awp-generated-body-batch-v1-plan-only'
        plan_path = ROOT / 'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1/generated-body-batch-v1-test-plan.json'
        with module.installed():
            plan = module.base.make_plan(plan_path, output)
        self.assertEqual(plan['schema'], 'owned-generated-body-batch-plan.14188.v1')
        self.assertEqual([case['public_tick'] for case in plan['cases']], [1548, 2548])
        self.assertEqual(plan['capture_contract']['reader_sha256'], module.BATCH_READER_SHA)
        self.assertFalse(plan['acceptance'])
        self.assertFalse(output.exists())
        recovery = plan['second_boundary_cursor_recovery']
        self.assertEqual(recovery['schema'], 'owned-generated-body-exact-step-recovery.14188.v2')
        self.assertEqual(recovery['prior_v3_overshoot']['argument'], 46)
        self.assertEqual(recovery['prior_v3_overshoot']['observed_cursor'], 2549)
        self.assertEqual(recovery['prior_v3_overshoot']['dispatch_trace_sha256'], module.V3_STEP_TRACE_SHA)
        self.assertEqual(recovery['prior_v3_overshoot']['trace_sha256'], module.V3_OVERSHOOT_TRACE_SHA)
        self.assertTrue(recovery['step_argument_is_evidence_calibrated_request_only'])
        self.assertFalse(recovery['public_advance_from_argument_assumed'])

    def test_canonical_closed_result_shape_passes_frozen_zero_qualifier(self):
        raw, actual_contract = actual_reader_fixture()
        raw['contract_sha256'] = module.BATCH_CONTRACT_SHA
        raw['physical_acceptance'] = False
        raw['process'] = {}
        exact = lambda tick: [{'tick': tick, 'stable_reads': [tick, tick]},
                              {'tick': tick, 'stable_reads': [tick, tick]}]
        fixed = {
            'C:/Program Files (x86)/Steam/steamapps/common/Counter-Strike Global Offensive/game/csgo/gameinfo.gi': '8835DD99A78AF3064018388E09CEBE384D48B6B1F1C21B848E47C4FAEEADD621',
            'C:/temp/ag2-native-finalization-20260930/lookat.txt': '8113F3E307FCDF61AD7B7A1E6B6A5C6B6140C60EDBC3332D139BEEDE9A4472F7',
            'C:/demoparser/lookat.txt': '7A5445AF88B705D585B916A4F8E8C1BE444852588C6890AE8E0AD62835E13CB7',
        }
        host = {'schema':'conversion-lane-read-only-census.14188.v2','apps':[],'ports':[],
                'occupancy_and_known_baselines_clear':True,
                'port_scope':'Local OR Remote ports 31339/31341/31402, ALL returned TCP states',
                'latest_all_nvidia_provider_event':{'record_id':76277},
                'baselines':[{'path':k,'expected_sha256':v,'observed_sha256':v,'matches':True} for k,v in fixed.items()]}
        with tempfile.TemporaryDirectory(dir=ROOT / '.scratch', prefix='generated-body-qualifier-shape-') as temp:
            temp = Path(temp)
            plan_path=temp/'plan.json'; output=ROOT/'.scratch'/('generated-body-qualifier-output-'+uuid.uuid4().hex)
            with module.installed(): plan=module.base.make_plan(plan_path,output)
            plan_path.write_text(json.dumps(plan),encoding='utf-8')
            plan_sha=module.sha(plan_path)
            raw['sources']=dict(plan['inputs'])
            cases=[]
            for ordinal, case in enumerate(plan['cases']):
                tick=case['public_tick']; pid=44001+ordinal; birth=987654321+ordinal; token=f'n14185_owner_batch_{ordinal}'
                case_raw=copy.deepcopy(raw)
                case_raw['process']={'pid':pid,'created_utc_ticks':birth,'owner_token':token}
                for obs in case_raw['engine_pause_two_pass']['observations']:
                    obs['context']['owner']['created_utc_ticks']=birth
                    obs['context']['owner']['owner_token']=token
                archive=temp / f'{tick}-body.json'; archive.write_text(json.dumps(case_raw),encoding='utf-8')
                session_path=temp / f'{tick}-session.json'
                session={'cs2_exited':True,'cs2_pid':None,'lookat_restored':True,'pid_released':pid,
                         'demo_sha256_pin':module.CANDIDATE_SHA,'expected_process_start_utc_ticks':birth,'owner_token':token}
                session_path.write_text(json.dumps(session),encoding='utf-8')
                owner={'owner_token_verified':True,'cs2_pid':pid,'expected_process_start_utc_ticks':birth,
                       'owner_token':token,'demo_sha256_pin':module.CANDIDATE_SHA}
                cleanup={'session_path':str(session_path),'session_sha256':module.sha(session_path),
                         'owned_pid_released':pid,'normal_finish':True,'config_restored':True}
                cases.append({'case':case,'owner':owner,'cleanup':cleanup,'owned_exit_code':0,'cleanup_errors':[],
                              'words':{'path':str(archive),'sha256':module.sha(archive),'raw':case_raw,
                                       'public_tick_bracket':exact(tick)}})
            result={'schema':'owned-controller-words-diagnostic-run.14188.v3',
                    'plan_path':str(plan_path.resolve()),'plan_sha256':plan_sha,'inputs':plan['inputs'],
                    'cases':cases,'normal_owned_cleanup':True,'images':0,'native_calls':0,
                    'process_memory_writes':0,'acceptance':False,'host_before':host,'host_after':host}
            result_path=temp/'result.json';result_path.write_text(json.dumps(result),encoding='utf-8')
            qualified=zero_qualifier.qualify(result_path,module.sha(result_path),plan_path,plan_sha,
                                               CONTRACT,module.BATCH_CONTRACT_SHA)
            self.assertEqual(len(qualified['rows']),20)
            self.assertFalse(qualified['physical_acceptance'])

    def test_actual_run_case_resolves_base_pose17_and_startup_before_cursor(self):
        class ReachedCursor(Exception): pass
        class Function:
            def __init__(self, callback): self.callback=callback
            def __call__(self,*args): return self.callback(*args)
        class Kernel:
            def __init__(self):
                self.OpenProcess=Function(lambda *args: 1)
                self.GetExitCodeProcess=Function(lambda handle,ptr: (setattr(ptr._obj,'value',0) or 1))
                self.CloseHandle=Function(lambda *args: 1)
        class FakeSession:
            def __init__(self, path, launched=True):
                self.path=Path(path)/'session.json'
                self.data={'cs2_pid':1234 if launched else None,'expected_process_start_utc_ticks':987654321,
                           'owner_token':'n14185_owner_fixture','cs2_exited':not launched,
                           'lookat_restored':True,'pid_released':1234}
            def assert_owned(self): return True
        class FakeNetCon:
            def __init__(self,*args): self.closed=False
            def connect(self): pass
            def close(self): self.closed=True
        helper=types.SimpleNamespace(NetCon=FakeNetCon,Session=lambda out,port: cleanup_session,
                                     base=types.SimpleNamespace(game_processes=lambda:[]))
        reached={}
        real_load=module.v9.load
        def load_mock(path,name):
            path=Path(path)
            if path==Path(module.base.PASSIVE):
                return types.SimpleNamespace(load_helper=lambda *args:helper)
            loaded=real_load(path,name)
            if path==Path(module.base.POSE17): reached['pose17']=loaded
            if path==Path(module.v9.STARTUP_PATH): reached['startup']=loaded
            return loaded
        with tempfile.TemporaryDirectory(dir=ROOT/'.scratch',prefix='generated-body-run-case-') as td:
            out=Path(td)/'case'; sess=FakeSession(out,True); cleanup_session=FakeSession(out,False)
            def fake_call(args,logpath,**kwargs):
                if 'launch' in args:
                    out.mkdir(exist_ok=True)
                    (out/'session.json').write_text('{}',encoding='utf-8')
                if 'finish' in args:
                    cleanup_session.data.update({'cs2_pid':None,'cs2_exited':True,'lookat_restored':True,'pid_released':1234})
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            def fake_cursor(case,candidate,out,nc,helper_arg,sess_arg,pose17,startup):
                reached['cursor']=(pose17,startup)
                self.assertEqual(Path(pose17.__file__).resolve(),Path(module.base.POSE17).resolve())
                self.assertTrue(callable(startup.pause_first_load))
                raise ReachedCursor()
            with module.installed(),patch.object(module.v9,'load',side_effect=load_mock),\
                 patch.object(module.base,'call',side_effect=fake_call),\
                 patch.object(module.base,'owner_state',return_value=sess),\
                 patch.object(module.base,'initialize_case_cursor',side_effect=fake_cursor),\
                 patch.object(ctypes,'WinDLL',return_value=Kernel()):
                with self.assertRaises(ReachedCursor):
                    module.base.run_case({},module.body_cases()[0],out)
            self.assertIn('cursor',reached)
            self.assertTrue(reached['startup'].pause_first_load)
            self.assertTrue((out/'partial-evidence.json').is_file())

    def test_production_run_case_reaches_reader_brackets_archive_and_cleanup(self):
        class Function:
            def __init__(self, callback): self.callback=callback
            def __call__(self,*args): return self.callback(*args)
        class Kernel:
            def __init__(self):
                self.OpenProcess=Function(lambda *args: 1)
                self.GetExitCodeProcess=Function(lambda handle,ptr: (setattr(ptr._obj,'value',0) or 1))
                self.CloseHandle=Function(lambda *args: 1)
        class SessionObj:
            def __init__(self,path,pid):
                self.path=Path(path)/'session.json'
                self.data={'cs2_pid':pid,'expected_process_start_utc_ticks':987654321,
                           'owner_token':'n14185_owner_run_case_fixture','owner_token_verified':True,
                           'demo_sha256_pin':module.CANDIDATE_SHA,'cs2_exited':pid is None,
                           'lookat_restored':True,'pid_released':1234}
            def assert_owned(self): return True
        class FakeNetCon:
            def __init__(self,*args): self.closed=False; self.calls=[]
            def connect(self): pass
            def stable_tick(self,reads,timeout):
                self.calls.append((reads,timeout)); return 1548
            def close(self): self.closed=True
        raw, _ = actual_reader_fixture()
        raw.update({'contract_sha256':module.BATCH_CONTRACT_SHA,'candidate_sha256':module.CANDIDATE_SHA,
                    'public_tick':None,'physical_acceptance':False,
                    'process':{'pid':1234,'created_utc_ticks':987654321,
                               'owner_token':'n14185_owner_run_case_fixture'}})
        initial={}
        helper=types.SimpleNamespace(NetCon=FakeNetCon,base=types.SimpleNamespace(game_processes=lambda:[]))
        def session_loader(out,port): return initial['cleanup'] if initial.get('closed') else initial['owner']
        helper.Session=session_loader
        real_load=module.v9.load
        loaded=[]
        def load_mock(path,name):
            path=Path(path)
            if path==Path(module.base.PASSIVE):
                return types.SimpleNamespace(load_helper=lambda *args:helper)
            result=real_load(path,name);loaded.append((path,result));return result
        with tempfile.TemporaryDirectory(dir=ROOT/'.scratch',prefix='generated-body-production-case-') as td:
            case_root=Path(td); out=case_root/'case'
            initial['owner']=SessionObj(out,1234);initial['cleanup']=SessionObj(out,None);initial['closed']=False
            def fake_call(args,logpath,**kwargs):
                argv=[str(x) for x in args]
                if 'launch' in argv:
                    out.mkdir(exist_ok=True)
                    (out/'session.json').write_text(json.dumps(initial['owner'].data),encoding='utf-8')
                elif 'finish' in argv:
                    initial['closed']=True
                    (out/'session.json').write_text(json.dumps(initial['cleanup'].data),encoding='utf-8')
                elif str(module.BATCH_READER) in argv:
                    target=Path(argv[argv.index('--output')+1])
                    target.write_text(json.dumps(raw),encoding='utf-8')
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            def cursor_stub(case,candidate,out,nc,helper_arg,sess,pose17,startup):
                self.assertEqual(Path(pose17.__file__).resolve(),Path(module.base.POSE17).resolve())
                self.assertTrue(callable(startup.pause_first_load))
                return {'startup_pause':{'observed':True},'backward_anchor_seek':{'tick':7750},
                        'backward_anchor_stable':{'tick':7750,'stable_reads':[7750,7750]},
                        'seek':{'tick':case['public_tick']},
                        'target_stable':{'tick':case['public_tick'],'stable_reads':[case['public_tick']]*2}}
            with module.installed(),patch.object(module.v9,'load',side_effect=load_mock),\
                 patch.object(module.base,'call',side_effect=fake_call),\
                 patch.object(module.base,'owner_state',return_value=initial['owner']),\
                 patch.object(module.base,'initialize_case_cursor',side_effect=cursor_stub),\
                 patch.object(ctypes,'WinDLL',return_value=Kernel()):
                stage=module.base.run_case({},module.body_cases()[0],out)
            self.assertEqual(stage['generated_body']['admission']['actor_count'],10)
            self.assertEqual(stage['words']['raw'],raw)
            self.assertEqual(len(stage['words']['public_tick_bracket']),2)
            self.assertTrue(all(x=={'tick':1548,'stable_reads':[1548,1548]} for x in stage['words']['public_tick_bracket']))
            self.assertTrue(Path(stage['words']['path']).is_file())
            self.assertEqual(json.loads(Path(stage['words']['path']).read_text()),raw)
            self.assertEqual(stage['owned_exit_code'],0)
            self.assertEqual(stage['cleanup_errors'],[])
            self.assertTrue(stage['cleanup']['normal_finish'] and stage['cleanup']['config_restored'])

    def test_actual_run_case_2548_recovery_reaches_scalar_reader_and_cleanup(self):
        class Function:
            def __init__(self, callback): self.callback=callback
            def __call__(self,*args): return self.callback(*args)
        class Kernel:
            def __init__(self):
                self.OpenProcess=Function(lambda *args: 1)
                self.GetExitCodeProcess=Function(lambda handle,ptr: (setattr(ptr._obj,'value',0) or 1))
                self.CloseHandle=Function(lambda *args: 1)
        class SessionObj:
            def __init__(self,path,pid):
                self.path=Path(path)/'session.json'
                self.data={'cs2_pid':pid,'expected_process_start_utc_ticks':987654321,
                           'owner_token':'n14185_owner_run_case_2548','owner_token_verified':True,
                           'demo_sha256_pin':module.CANDIDATE_SHA,'cs2_exited':pid is None,
                           'lookat_restored':True,'pid_released':1234}
            def assert_owned(self): return True
        events=[]
        class FakeNC:
            def __init__(self,*args): self.closed=False; self.stable_calls=0; self.marks=iter([2547]+[2548]*5)
            def connect(self): pass
            def command(self,commands,timeout=5):
                row=list(commands); events.append(('command',row)); return 'fresh command acknowledgement'
            def stable_tick(self,reads,timeout):
                events.append(('stable',reads,timeout)); self.stable_calls+=1
                if self.stable_calls<=4:return 7750
                if self.stable_calls<=8:return 2502
                return 2548
            def marked_tick(self,timeout=5):
                value=next(self.marks); events.append(('mark',value)); return value
            def close(self): self.closed=True; events.append(('close',))
        raw,_=actual_reader_fixture()
        raw.update({'contract_sha256':module.BATCH_CONTRACT_SHA,'candidate_sha256':module.CANDIDATE_SHA,
                    'public_tick':None,'physical_acceptance':False,
                    'process':{'pid':1234,'created_utc_ticks':987654321,'owner_token':'n14185_owner_run_case_2548'}})
        initial={}
        helper=types.SimpleNamespace(NetCon=FakeNC,base=types.SimpleNamespace(game_processes=lambda:[]))
        def session_loader(out,port):return initial['cleanup'] if initial.get('closed') else initial['owner']
        helper.Session=session_loader
        class PassiveQuery:
            @staticmethod
            def record_console_commands(*args):events.append(('passive-query',))
        pose17=types.SimpleNamespace(passive_query=PassiveQuery())
        startup=types.SimpleNamespace(pause_first_load=lambda *args:(events.append(('startup',)) or {'observed':True}))
        class FakeHelper:
            NetCon=FakeNC
            Session=staticmethod(session_loader)
            base=types.SimpleNamespace(game_processes=lambda:[])
            @staticmethod
            def seek_paused_tick(nc,tick):
                events.append(('seek',tick))
                if tick==2548:raise TimeoutError('paused seek to demo tick 2548 exceeded 20s during exact target wait')
                return {'demo_tick':tick}
        helper.seek_paused_tick=FakeHelper.seek_paused_tick
        real_load=module.v9.load
        def load_mock(path,name):
            path=Path(path)
            if path==Path(module.base.PASSIVE):return types.SimpleNamespace(load_helper=lambda *args:helper)
            if path==Path(module.base.POSE17):return pose17
            if path==Path(module.v9.STARTUP_PATH):return startup
            return real_load(path,name)
        with tempfile.TemporaryDirectory(dir=ROOT/'.scratch',prefix='generated-body-2548-run-case-') as td:
            out=Path(td)/'case'; initial['owner']=SessionObj(out,1234); initial['cleanup']=SessionObj(out,None); initial['closed']=False
            def fake_call(args,logpath,**kwargs):
                argv=[str(x) for x in args]
                if 'launch' in argv:
                    out.mkdir(exist_ok=True); (out/'session.json').write_text(json.dumps(initial['owner'].data),encoding='utf-8')
                elif 'finish' in argv:
                    initial['closed']=True; (out/'session.json').write_text(json.dumps(initial['cleanup'].data),encoding='utf-8')
                elif str(module.BATCH_READER) in argv:
                    target=Path(argv[argv.index('--output')+1]); target.write_text(json.dumps(raw),encoding='utf-8')
                return types.SimpleNamespace(returncode=0,stdout='',stderr='')
            with module.installed(),patch.object(module.v9,'load',side_effect=load_mock),\
                 patch.object(module.base,'call',side_effect=fake_call),\
                 patch.object(module.base,'owner_state',return_value=initial['owner']),\
                 patch.object(ctypes,'WinDLL',return_value=Kernel()),\
                 patch.object(module.time,'sleep',return_value=None):
                stage=module.base.run_case({},module.body_cases()[1],out)
            self.assertEqual(stage['generated_body']['admission']['actor_count'],10)
            self.assertEqual(stage['bounded_cursor_recovery']['step_argument'],45)
            self.assertEqual(stage['bounded_cursor_recovery']['endpoint_target_stable_reads'],5)
            self.assertTrue(stage['cleanup']['normal_finish'] and stage['cleanup']['config_restored'])
            self.assertEqual(stage['cleanup_errors'],[])
            self.assertTrue(FakeNC)
            self.assertLess(events.index(('command',['demo_timescale 1'])),events.index(('seek',7750)))
            self.assertLess(events.index(('seek',7750)),events.index(('seek',2548)))
            self.assertLess(events.index(('seek',2548)),events.index(('command',['demo_step_tick 45'])))
            self.assertEqual(sum(e==('command',['demo_step_tick 45']) for e in events),1)
            self.assertEqual(stage['words']['public_tick_bracket'][0]['tick'],2548)

    def test_installed_context_restores_lifecycle_globals(self):
        base = module.base
        before = {key: getattr(base, key) for key in ('WORLD', 'CASES', 'run_case', 'make_plan', 'write_new')}
        with module.installed():
            self.assertEqual([c['public_tick'] for c in base.CASES], [1548, 2548])
            self.assertNotEqual(base.run_case, before['run_case'])
        for key, value in before.items(): self.assertIs(getattr(base, key), value)

if __name__ == '__main__': unittest.main()

