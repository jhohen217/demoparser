import copy
import importlib.util
import json
import unittest
import tempfile
import hashlib
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / 'tools/weapon_zoo/run_awp_generated_body_batch_14188_v1.py'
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

    def test_installed_context_restores_lifecycle_globals(self):
        base = module.base
        before = {key: getattr(base, key) for key in ('WORLD', 'CASES', 'run_case', 'make_plan', 'write_new')}
        with module.installed():
            self.assertEqual([c['public_tick'] for c in base.CASES], [1548, 2548])
            self.assertNotEqual(base.run_case, before['run_case'])
        for key, value in before.items(): self.assertIs(getattr(base, key), value)

if __name__ == '__main__': unittest.main()
