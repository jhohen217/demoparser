"""Real current admission/executor composition; final external boundary replaced."""
import copy,importlib.util,json,pathlib,tempfile,unittest
from unittest.mock import patch
P=pathlib.Path(__file__).with_name('run_cumulative_sequence_age_attachment_diagnostic_14188_v1.py')
S=importlib.util.spec_from_file_location('twofield_actual_adapter_test',P);M=importlib.util.module_from_spec(S);S.loader.exec_module(M)
MANIFEST=M.ROOT/'reports/build-transition-14188-20261001/clean-recovery-diagnostic-manifest-v1/manifest-event76277-current.json'
MH='1B5B2967B3BBA2293E5E86690ADEF05681400206432EC7754238CEB87578218B'
PLAN=M.CP/'cumulative-wb326-sequence-age-attachment-root-plan-v2.json'

class ExactDerivedAdmission(unittest.TestCase):
    def test_actual_v3_v1_v20_roundtrip_at_final_external_boundary(self):
        disk=M.read(PLAN);v3=M.parent.v3;v2,startup,metric=v3.modules();v1,_=v2._modules();old_load=v3.load_base;observed=[]
        def load(version):
            base,verifier,*rest=old_load(version)
            def no_native(path,pin):
                plan=M.read(path);actual=base.prepare(pathlib.Path(plan['output']),pathlib.Path(plan['candidate']),plan['candidate_sha256'],pathlib.Path(plan['schedule']),plan['kind'],pathlib.Path(plan['proof']),plan['proof_sha256'],plan['source_kind'])
                self.assertEqual(actual,plan);self.assertEqual(actual,json.loads(json.dumps(actual)))
                self.assertEqual(actual['parent_cumulative_rebuild_admission']['candidate_sha256'],M.BASE_SHA)
                self.assertEqual(actual['sequence_age_derivation']['applied_write_count'],308)
                self.assertEqual(actual['startup_claimed_tick_contract'],[0,1])
                self.assertEqual(actual['requested_launch_contract']['fps_max'],30)
                self.assertFalse(actual['acceptance']);self.assertFalse(actual['native_success_inherited']);self.assertFalse(actual['full_noimage_validation_passed'])
                observed.append(True);return 'FINAL_EXTERNAL_BOUNDARY_NOT_EXECUTED'
            base.execute=no_native;return base,verifier,*rest
        with patch.object(v2,'_modules',return_value=(v1,startup)),patch.object(v3,'modules',return_value=(v2,startup,metric)),patch.object(v3,'load_base',side_effect=load):
            self.assertEqual(M.execute(PLAN,M.sha(PLAN),MANIFEST,MH),'FINAL_EXTERNAL_BOUNDARY_NOT_EXECUTED')
        self.assertEqual(observed,[True]);self.assertFalse(pathlib.Path(disk['output']).exists())

    def test_semantic_overclaim_rejected_before_external_boundary(self):
        disk=M.read(PLAN);disk['acceptance']=True
        with tempfile.TemporaryDirectory(dir=M.ROOT/'.scratch') as out:
            p=pathlib.Path(out)/'wrong.json';p.write_text(json.dumps(disk))
            with patch.object(M.parent.v3,'_execute') as native:
                with self.assertRaisesRegex(ValueError,'scope/source overclaim'):M.execute(p,M.sha(p),MANIFEST,MH)
                native.assert_not_called()

    def test_foreign_demo_or_kind_refused_before_qualifier(self):
        with patch.object(M,'verify_derivation') as audit:
            for demo,kind in ((M.BASE,'diagnostic'),(M.DEMO,'candidate')):
                with self.assertRaises(ValueError):M.prepare(None,None,'v20',MANIFEST,MH,M.ROOT/'.scratch/never-created',demo,M.DEMO_SHA,M.PARENT_SCHEDULE,kind,M.PROOF,M.PROOF_SHA)
            audit.assert_not_called()

    def test_wrong_restore_or_unapproved_third_field_refused(self):
        original=M.read;schedule_path=pathlib.Path(original(M.PROOF)['schedule']['path'])
        for mutation in ('restore','third_field','bool'):
            bad=copy.deepcopy(original(schedule_path))
            if mutation=='restore':bad['writes'][-1]['value']['value']=1783.921875
            elif mutation=='third_field':bad['writes'][-1]['field_path']=[138]
            else:bad['writes'][0]['value']['value']=True
            def changed(path):return bad if pathlib.Path(path)==schedule_path else original(path)
            with patch.object(M,'read',changed),self.assertRaisesRegex(ValueError,'Only specified'):M.verify_derivation()

if __name__=='__main__':unittest.main()
