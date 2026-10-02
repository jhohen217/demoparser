import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).with_name('run_paired_evaluated_pose_cache_operands_14188_v1.py')
spec = importlib.util.spec_from_file_location('paired_pose_cache_runner_test', SOURCE)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)


class V7CursorCompositionTests(unittest.TestCase):
    def invoke_case(self, case):
        calls=[]
        class FakeLife:
            def write_new(self,*args): calls.append(('write_new',args))
            def exact_tick(self,helper,nc,tick): return {'tick':tick,'stable_reads':[tick,tick]}
        class FakeNC:
            def command(self,commands,timeout):
                calls.append(('timescale',commands,timeout)); return 'timescale set\n'
        class Passive:
            def record_console_commands(self,*args): calls.append(('passive_query',args))
        class FakeV7:
            def initialize_case_cursor_v5(self,*args):
                calls.append(('v7_initialize',args))
                return {'startup_pause':{'held':True},'backward_anchor_seek':{'target':case['backward_anchor_tick']},
                        'backward_anchor_stable':{'tick':case['backward_anchor_tick']},
                        'seek':{'target':case['public_tick']},
                        'target_stable':{'demo_tick':case['public_tick'],'readbacks':[case['public_tick']]*2}}
        life=FakeLife(); nc=FakeNC(); pose=type('Pose',(),{'passive_query':Passive()})()
        original_load=mod.load
        try:
            mod.load=lambda path,name: FakeV7() if Path(path)==mod.SOURCE_SEEK else original_load(path,name)
            result=mod.initialize_case_cursor(life,case,Path(case['demo']),Path('out'),nc,object(),object(),pose,object())
        finally:
            mod.load=original_load
        self.assertEqual(result['target_stable']['tick'],case['public_tick'])
        self.assertEqual(calls[0][0],'v7_initialize')
        self.assertEqual(calls[0][1][0],case)
        self.assertEqual(calls[0][1][1],Path(case['demo']))
        self.assertEqual(calls[0][1][-1],life)

    def test_recovery_receipt_shape_is_preserved_and_exact_tick_is_rebracketed(self):
        case=mod.CASES[0]; calls=[]
        class FakeLife:
            def exact_tick(self,helper,nc,tick):
                calls.append(tick); return {'tick':tick,'stable_reads':[tick,tick]}
        class FakeV7:
            def initialize_case_cursor_v5(self,*args):
                return {'seek':{'recovery':{'exact_target_brackets':[
                    {'tick':6988,'stable_reads':[6988,6988]},{'tick':6988,'stable_reads':[6988,6988]}]}},
                    'target_stable':{'tick':6988,'stable_reads':[6988,6988]}}
        original_load=mod.load
        try:
            mod.load=lambda path,name:FakeV7() if Path(path)==mod.SOURCE_SEEK else original_load(path,name)
            result=mod.initialize_case_cursor(FakeLife(),case,Path(case['demo']),Path('out'),object(),object(),object(),object(),object())
        finally: mod.load=original_load
        self.assertEqual(result['target_helper_seek_receipt'],[
            {'tick':6988,'stable_reads':[6988,6988]},{'tick':6988,'stable_reads':[6988,6988]}])
        self.assertEqual(result['target_stable'],{'tick':6988,'stable_reads':[6988,6988]})
        self.assertEqual(calls,[6988])

    def test_reference_uses_qualified_7600_anchor_then_exact_6988(self):
        self.invoke_case(mod.CASES[0])

    def test_candidate_uses_qualified_7750_anchor_then_exact_1549(self):
        self.invoke_case(mod.CASES[1])

    def test_unqualified_anchor_or_tick_fails_before_initializer(self):
        for index,bad in ((0,{'backward_anchor_tick':7750}), (1,{'public_tick':6988})):
            case=dict(mod.CASES[index]); case.update(bad)
            with self.assertRaisesRegex(ValueError,'qualified recording'):
                mod.initialize_case_cursor(object(),case,Path(case['demo']),Path('out'),object(),object(),object(),object(),object())

    def test_seek_receipt_hash_is_a_required_preflight_pin(self):
        old=mod.REFERENCE_ANCHOR_RECEIPT_SHA
        try:
            mod.REFERENCE_ANCHOR_RECEIPT_SHA='0'*64
            with self.assertRaisesRegex(ValueError,'seek receipts changed'):
                mod.current_pins()
        finally:
            mod.REFERENCE_ANCHOR_RECEIPT_SHA=old

    def test_saved_plan_reprepares_exactly_without_creating_output(self):
        plan_path=mod.REPORTS/'two-tick-geometry-cpu-checkpoint-v1/paired-evaluated-pose-cache-operands-v1-plan.json'
        plan=json.loads(plan_path.read_text(encoding='utf-8'))
        rebuilt=mod.make_plan(plan_path,plan['output_root'])
        self.assertEqual(rebuilt,plan)
        self.assertFalse(Path(plan['output_root']).exists())
        self.assertEqual([r['case']['backward_anchor_tick'] for r in plan['cases']],[7600,7750])
        self.assertEqual([r['case']['public_tick'] for r in plan['cases']],[6988,1549])
        contract=plan['capture_contract']
        self.assertTrue(contract['cache_operand_diagnostic_records_initial_and_fresh_buffer_count_mask'])
        self.assertTrue(contract['cache_operand_diagnostic_remains_strict_on_every_mismatch'])
        self.assertEqual(contract['cache_operand_diagnostic_reader_sha256'],mod.sha(mod.OPERAND_READER))

    def test_frozen_reader_failure_is_retained_at_the_consumed_sidecar_path(self):
        cli=mod.load(mod.CACHE_CLI,'paired_cache_cli_failure_test')
        temp=Path(tempfile.mkdtemp(prefix='paired-cache-cli-test-',dir=mod.SCRATCH)).resolve()
        original_full,original_body=cli.full.capture,cli.body.capture
        try:
            for mode in ('full','body'):
                output=temp/(mode+'.json')
                def fail(args):
                    error=ValueError('synthetic bounded reader failure '+mode)
                    error.body_cache_evidence={'raw':'bounded operand','reader':mode}
                    raise error
                if mode=='full':cli.full.capture=fail
                else:cli.body.capture=fail
                args=type('Args',(),{'reader':mode,'output':output})()
                with self.assertRaisesRegex(ValueError,'synthetic bounded reader failure '+mode):
                    cli.execute(args)
                sidecar=output.with_name(output.name+'.failure.json')
                evidence=json.loads(sidecar.read_text(encoding='utf-8'))
                self.assertEqual(evidence['original_output'],str(output))
                self.assertEqual(evidence['error']['message'],'synthetic bounded reader failure '+mode)
                self.assertEqual(evidence['body_cache_evidence'],{'raw':'bounded operand','reader':mode})
                self.assertFalse(output.exists())
        finally:
            cli.full.capture,cli.body.capture=original_full,original_body
            self.assertTrue(temp.resolve().is_relative_to(mod.SCRATCH.resolve()))
            shutil.rmtree(temp)


if __name__=='__main__': unittest.main()
