"""Bounded CPU tests for the prepare/admission path; never launches a game."""
import importlib.util,json,sys,unittest,uuid
from types import SimpleNamespace
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
RUNNER=Path(__file__).with_name('run_controller_words_diagnostic_14188_v3.py')
spec=importlib.util.spec_from_file_location('controller_words_runner_test',RUNNER)
runner=importlib.util.module_from_spec(spec);sys.modules[spec.name]=runner;spec.loader.exec_module(runner)

class DiagnosticPlanTests(unittest.TestCase):
    def setUp(self):
        tag=uuid.uuid4().hex
        self.plan_path=runner.SCRATCH/f'controller-words-test-{tag}.json'
        self.output=runner.SCRATCH/f'controller-words-output-test-{tag}'
    def tearDown(self):
        for p in (self.plan_path,self.plan_path.with_name(self.plan_path.stem+'-tampered.json')):
            if p.exists():p.unlink()
    def test_exact_inputs_and_target_only_contract_rejoins(self):
        plan=runner.make_plan(self.plan_path,self.output)
        runner.write_new(self.plan_path,plan)
        self.assertEqual(runner.verify_plan(self.plan_path,runner.sha(self.plan_path)),plan)
        self.assertEqual([c['public_tick'] for c in plan['cases']],[1549])
        self.assertEqual([c['source_pawn_index'] for c in plan['cases']],[326])
        self.assertEqual(len(plan['inputs']),len(set(plan['inputs'])))
        self.assertFalse(plan['capture_contract']['acceptance'])
        self.assertFalse(plan['capture_contract']['hook_injection'])
        self.assertFalse(plan['capture_contract']['bone_capture'])
        self.assertEqual([c['backward_anchor_tick'] for c in plan['cases']],[7750])
        self.assertEqual(plan['cases'][0]['source_actor'],'Stone')
        self.assertEqual(plan['cases'][0]['recorded_name'],'Srb-011')
        self.assertEqual(plan['reused_v2_evidence']['actual_target_recorded_pawn_handle'],22577478)
        self.assertTrue(plan['capture_contract']['maintained_startup_pause'])
        self.assertTrue(plan['capture_contract']['passive_query_worker_installed_before_startup'])
    def test_rehashed_semantic_mutation_is_rejected(self):
        plan=runner.make_plan(self.plan_path,self.output)
        plan['cases'][0]['public_tick']=1550
        altered=self.plan_path.with_name(self.plan_path.stem+'-tampered.json')
        plan['plan_path']=str(altered.resolve());runner.write_new(altered,plan)
        with self.assertRaisesRegex(ValueError,'Prepared contract/source pins changed'):
            runner.verify_plan(altered,runner.sha(altered))
    def test_candidate_digest_change_is_rejected_before_output(self):
        saved=runner.CASES[0]['candidate_sha256']
        try:
            runner.CASES[0]['candidate_sha256']='0'*64
            with self.assertRaisesRegex(ValueError,'Pinned candidate changed'):
                runner.make_plan(self.plan_path,self.output)
        finally:runner.CASES[0]['candidate_sha256']=saved
        self.assertFalse(self.output.exists())
    def test_output_must_be_new_direct_scratch_child(self):
        with self.assertRaisesRegex(ValueError,'direct C:.scratch child'):
            runner.output_path(runner.SCRATCH/'nested'/'bad')
        self.output.mkdir()
        with self.assertRaisesRegex(ValueError,'Output already exists'):
            runner.output_path(self.output)
        self.output.rmdir()
    def test_words_contract_is_raw_and_nonaccepting(self):
        plan=runner.make_plan(self.plan_path,self.output)
        contract=plan['capture_contract']
        self.assertEqual(contract['controller_bytes'],'B0..C3 (20 bytes)')
        self.assertEqual(contract['entity_clock_bytes'],'3B4..3BB (8 bytes)')
        self.assertTrue(contract['world_binding_fresh_per_capture'])
        self.assertEqual(contract['sequence_semantics'],'unproven')
    def test_world7_cli_binds_each_target_and_observer_to_exact_recorded_actor(self):
        sess=SimpleNamespace(data={'cs2_pid':234,'expected_process_start_utc_ticks':12345,'owner_token':'owner'})
        for actor in (165,326):
            case={'source_pawn_index':actor}
            args=runner.world_cli_args(case,sess,observer_only=True)
            self.assertEqual(args[args.index('--target-index')+1],str(actor))
            self.assertEqual(args[args.index('--observer-control-index')+1],str(actor))
            self.assertIn('--observer-only',args)
            bound=runner.world_cli_args(case,sess,expected_handle=0x10000+actor)
            self.assertEqual(bound[bound.index('--expected-handle')+1],hex(0x10000+actor))
            self.assertNotIn('--observer-only',bound)
    def test_selector_adapter_calls_v3_shape_and_persists_callback_outputs(self):
        out=runner.SCRATCH/f'controller-words-selector-test-{uuid.uuid4().hex}';out.mkdir()
        class Spy:
            def select(self,nc,tick,target,sess,directory,names,observe,exact_tick,write):
                self.assertions=(tick,target,names(),observe('selector-observer'),exact_tick(nc,tick),write is runner.write_new)
                write(directory/'selector-adapter-call.json',{'diagnostic':True})
                return {'pawn_full_handle':0x10000+target,'controller_full_handle':0x20000+target}
        class Helper:
            pass
        class NC:
            def stable_tick(self,reads,timeout):return 6988
        spy=Spy();names={'schema':'fixture'};obs=lambda label:{'label':label}
        result=runner.select_named_target(spy,NC(),6988,165,object(),out,names,obs,Helper())
        self.assertEqual(result['pawn_full_handle'],0x10000+165)
        self.assertEqual(spy.assertions,(6988,165,names,{'label':'selector-observer'},{'stable_reads':[6988,6988],'tick':6988},True))
        self.assertTrue((out/'selector-adapter-call.json').is_file())
        (out/'selector-adapter-call.json').unlink();out.rmdir()
    def test_actual_word_admission_uses_before_after_raw_bytes(self):
        sample={'controller_b0_c3_raw_hex':'00'*20,'entity_3b4_3bb_raw_hex':'00'*8,
                'pointer_acquisition':{'stable_two_pass':True}}
        raw={'schema':'owned-native-animation-controller-raw-words.14188.v1','acceptance':False,
             'observation':{'sampled_state_equal':True,'observations':[{}, {}, {}],'before':sample,'after':dict(sample)}}
        self.assertEqual(runner.admit_word_result(raw)['before'],sample)
        bad=json.loads(json.dumps(raw));bad['observation']['after']['controller_b0_c3_raw_hex']='01'*20
        with self.assertRaisesRegex(ValueError,'Raw words changed'):
            runner.admit_word_result(bad)
    def test_actual_startup_and_backward_anchor_precede_exact_target_seek(self):
        events=[]
        class Session:
            def assert_owned(self):events.append('owner')
        class Helper:
            def seek_paused_tick(self,nc,tick):events.append(('seek',tick));return {'tick':tick}
        class NC:
            def stable_tick(self,reads,timeout):
                tick=events[-1][1]
                events.append(('stable',tick));return tick
        class PassiveQuery:
            def record_console_commands(self,helper,nc,out,guard):
                events.append('worker');guard()
        class Pose17:pass
        Pose17.passive_query=PassiveQuery()
        class Startup:
            @staticmethod
            def pause_first_load(nc,helper,candidate,sess,out):
                events.append('startup');sess.assert_owned();return {'initial_pause':True}
        got=runner.initialize_case_cursor({'backward_anchor_tick':7600,'public_tick':6988},Path('demo.dem'),Path('out'),NC(),Helper(),Session(),Pose17,Startup)
        self.assertEqual([x for x in events if isinstance(x,tuple) and x[0]=='seek'],[('seek',7600),('seek',6988)])
        self.assertLess(events.index('worker'),events.index('startup'))
        self.assertLess(events.index('startup'),events.index(('seek',7600)))
        self.assertEqual(got['backward_anchor_stable']['tick'],7600)
        self.assertEqual(got['target_stable']['tick'],6988)
    def test_target_never_accepts_neighbor_tick_after_exact_seek(self):
        class Session:
            def assert_owned(self):pass
        class Helper:
            def seek_paused_tick(self,nc,tick):return {'requested':tick}
        class NC:
            def __init__(self):self.calls=0
            def stable_tick(self,reads,timeout):
                self.calls+=1
                return 7600 if self.calls<=2 else 6987
        class P:
            def record_console_commands(self,*args):pass
        class Parent:pass
        Parent.passive_query=P()
        class S:
            @staticmethod
            def pause_first_load(*args):return {}
        with self.assertRaisesRegex(ValueError,'Paused public tick differs'):
            runner.initialize_case_cursor({'backward_anchor_tick':7600,'public_tick':6988},Path('demo.dem'),Path('out'),NC(),Helper(),Session(),Parent,S)
    def test_reuses_only_closed_reference_and_known_name_failure_as_prior_evidence(self):
        admitted=runner.admit_v2_reference_artifacts()
        self.assertEqual(admitted['actual_target_native_name'],'Srb-011')
        self.assertEqual(admitted['scope'],'reuse closed B3FE reference; target AC605 prior attempt failed on wrong name and is not a word measurement')
    def test_wrong_recorded_name_is_rejected_by_live_name_gate(self):
        names={'schema':'owned-reciprocal-controller-name-census.14188.v3','after':[{'name':'Stone'}]}
        case={'recorded_name':'Srb-011'}
        with self.assertRaisesRegex(ValueError,'recorded case identity'):
            runner.require_recorded_name(names,case)

if __name__=='__main__':unittest.main(verbosity=2)
