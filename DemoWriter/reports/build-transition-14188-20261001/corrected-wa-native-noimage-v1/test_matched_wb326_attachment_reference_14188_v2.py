import copy,importlib.util,json,tempfile,unittest,ast
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('matched_test',HERE/'run_matched_wb326_attachment_reference_14188_v2.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
CP=m.ROOT/'reports/build-transition-14188-20261001/two-tick-geometry-cpu-checkpoint-v1'
PLAN=CP/'matched-wb326-reference-root-plan-v3.json'
class Matched(unittest.TestCase):
    def setUp(self):self.p=json.loads(PLAN.read_text())
    def reconstruct(self):
        p=self.p;b,v,*_=m.load_base('v19')
        return m.prepare(b,v,'v19',Path(p['recovery_manifest_path']),p['recovery_manifest_sha256'],Path(p['output']),Path(p['candidate']),p['candidate_sha256'],Path(p['schedule']),p['kind'],Path(p['proof']),p['proof_sha256'],p['source_kind'])
    def test_actual_plan_reprepare_json_and_all_pins(self):
        self.assertEqual(self.reconstruct(),self.p)
        self.assertTrue(all(m.sha(path)==h for path,h in self.p['pins'].items()))
        self.assertEqual(self.p['backward_anchor_tick'],7600);self.assertEqual(m.source_proof()[0]['recorded_public_range'],[1,7701]);self.assertEqual(self.p['samples'][0]['tick'],6988);self.assertEqual(self.p['samples'][0]['target_index'],165)
        self.assertEqual(self.p['requested_launch_contract']['fps_max'],30);self.assertFalse(self.p['images_requested']);self.assertFalse(self.p['acceptance'])
    def test_real_v3_v1_execution_until_final_boundary(self):
        v2,startup,metric=m.v3.modules();v1,_=v2._modules();old=m.load_base;seen=[]
        def loaded(version):
            base,verifier,*rest=old(version)
            def boundary(path,pin):
                d=json.loads(Path(path).read_text());actual=base.prepare(Path(d['output']),Path(d['candidate']),d['candidate_sha256'],Path(d['schedule']),d['kind'],Path(d['proof']),d['proof_sha256'],d['source_kind'])
                self.assertEqual(actual,d);seen.append(True);return 'NO_EXTERNAL_BOUNDARY'
            base.execute=boundary;return base,verifier,*rest
        with patch.object(m,'load_base',side_effect=loaded),patch.object(v2,'_modules',return_value=(v1,startup)),patch.object(m.v3,'modules',return_value=(v2,startup,metric)):
            p=self.p;self.assertEqual(m.execute(PLAN,m.sha(PLAN),Path(p['recovery_manifest_path']),p['recovery_manifest_sha256']),'NO_EXTERNAL_BOUNDARY')
        self.assertEqual(seen,[True])
    def test_actual_five_owned_signatures_and_owner_negative(self):
        row=json.loads((m.ROOT/'.scratch/attachment30-current76277-prepared/Awp326Direct1549-r0-before.json').read_text())
        m.inventory_bracket(row)
        for mutate in ('owner','subclass','duplicate','missing'):
            bad=copy.deepcopy(row);items=bad['target']['inactive_same_owner']
            if mutate=='owner':items[0]['presentation']['owner_handle']+=1
            if mutate=='subclass':items[0]['econ_identity']['subclass_id']+=1
            if mutate=='duplicate':items[0]['identity']['handle']=bad['target']['active']['identity']['handle']
            if mutate=='missing':items.pop()
            with self.assertRaises(ValueError):m.inventory_bracket(bad)
    def test_wrong_scope_or_typed_tick_refused(self):
        p=self.p;base,verifier,*_=m.load_base('v19')
        with self.assertRaises(ValueError):m.prepare(base,verifier,'v19',Path(p['recovery_manifest_path']),p['recovery_manifest_sha256'],Path(p['output']),Path(p['candidate']),p['candidate_sha256'],Path(p['schedule']),'candidate',Path(p['proof']),p['proof_sha256'])
        contract=json.loads(Path(p['schedule']).read_text());contract['samples'][0]['tick']=True
        with self.assertRaises(ValueError):base.validate_schedule(contract,'genuine_recording_diagnostic')
    def test_capture_and_finally_original_AST(self):
        base,*_=m.load_base('v19');original=ast.parse(Path(base.__file__).read_text());loaded=ast.parse(Path(base.__file__).read_text())
        # load_base specializes only two preparation functions and bracket;
        # execute is the exact original V3-produced method, its code untouched.
        original_base,*_=m.ORIGINAL_LOAD('v19')
        self.assertEqual(base.execute.__code__.co_code,original_base.execute.__code__.co_code)
        self.assertEqual(base.execute.__code__.co_consts,original_base.execute.__code__.co_consts)

if __name__=='__main__':unittest.main()
