import importlib.util, json, unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
RUNNER=HERE/'run_derived_sequence_attachment_14188_v2.py'
spec=importlib.util.spec_from_file_location('derived_scalar_v2_test_target',RUNNER)
mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
PLAN=mod.ROOT/'reports/build-transition-14188-20261001/awp-sequence-one-field-ab-v2-audit-v1/attachment35-derived-scalar-plan.json'
OUT=mod.ROOT/'.scratch/attachment35-sequence-awp-f812'

class ManifestBoundDerivedScalarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base,cls.verifier,*_=mod.v3.load_base('v20')
        v2,_,_=mod.v3.modules();v1,_=v2._modules()
        v1.bind(cls.base,cls.verifier,mod.MANIFEST,mod.MANIFEST_SHA)

    def valid(self):
        return mod.prepare(self.base,self.verifier,'v20',mod.MANIFEST,mod.MANIFEST_SHA,OUT,
            mod.DERIVED,mod.DERIVED_SHA,mod.SCHEDULE,'diagnostic',mod.PROOF,mod.PROOF_SHA,mod.SOURCE_KIND)

    def test_actual_prepare_preserves_current_v3_gates_and_parent_scope(self):
        plan=self.valid()
        disk=json.loads(PLAN.read_text(encoding='utf-8-sig'))
        self.assertEqual(plan,disk)
        self.assertEqual(plan['candidate_sha256'],mod.DERIVED_SHA)
        self.assertEqual(plan['derived_scalar_parent']['candidate_sha256'],mod.BASE_SHA)
        self.assertEqual(plan['derived_scalar_parent']['proof_sha256'],mod.PROOF_SHA)
        self.assertEqual(plan['recovery_context_admission']['expected_nvidia_event_record_id'],76277)
        self.assertEqual(plan['startup_claimed_tick_contract'],[0,1])
        self.assertEqual(plan['root_only_metric_sha256'],'4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639')
        self.assertFalse(plan['root_only_physical_acceptance'])
        self.assertFalse(plan['acceptance']);self.assertFalse(plan['native_success_inherited'])
        self.assertFalse(plan['full_noimage_validation_passed'])
        self.assertTrue(all(mod.sha(path)==pin for path,pin in plan['pins'].items()))

    def test_manifest_event_mismatch_rejected_before_parent_prepare(self):
        old=mod.ORIGINAL_V3_PREPARE;calls=[]
        mod.ORIGINAL_V3_PREPARE=lambda *a,**k:(calls.append(1) or {})
        try:
            with self.assertRaisesRegex(ValueError,'pinned current event76277'):
                mod.prepare(self.base,self.verifier,'v20',mod.MANIFEST,'0'*64,OUT,
                    mod.DERIVED,mod.DERIVED_SHA,mod.SCHEDULE,'diagnostic',mod.PROOF,mod.PROOF_SHA,mod.SOURCE_KIND)
        finally:mod.ORIGINAL_V3_PREPARE=old
        self.assertEqual(calls,[])

    def test_wrong_derived_input_rejected_before_parent_prepare(self):
        old=mod.ORIGINAL_V3_PREPARE;calls=[]
        mod.ORIGINAL_V3_PREPARE=lambda *a,**k:(calls.append(1) or {})
        try:
            with self.assertRaisesRegex(ValueError,'exact F812'):
                mod.prepare(self.base,self.verifier,'v20',mod.MANIFEST,mod.MANIFEST_SHA,OUT,
                    mod.BASE,mod.BASE_SHA,mod.SCHEDULE,'diagnostic',mod.PROOF,mod.PROOF_SHA,mod.SOURCE_KIND)
        finally:mod.ORIGINAL_V3_PREPARE=old
        self.assertEqual(calls,[])

    def test_wrong_original_proof_scope_rejected(self):
        with self.assertRaisesRegex(ValueError,'original 8D278 proof'):
            mod.prepare(self.base,self.verifier,'v20',mod.MANIFEST,mod.MANIFEST_SHA,OUT,
                mod.DERIVED,mod.DERIVED_SHA,mod.SCHEDULE,'diagnostic',mod.DERIVED,mod.DERIVED_SHA,mod.SOURCE_KIND)

    def test_wrong_kind_or_version_rejected(self):
        with self.assertRaisesRegex(ValueError,'fixed derived-scalar diagnostic'):
            mod.prepare(self.base,self.verifier,'v20',mod.MANIFEST,mod.MANIFEST_SHA,OUT,
                mod.DERIVED,mod.DERIVED_SHA,mod.SCHEDULE,'genuine',mod.PROOF,mod.PROOF_SHA,mod.SOURCE_KIND)
        with self.assertRaisesRegex(ValueError,'frozen Attachment V20'):
            mod.prepare(self.base,self.verifier,'v19',mod.MANIFEST,mod.MANIFEST_SHA,OUT,
                mod.DERIVED,mod.DERIVED_SHA,mod.SCHEDULE,'diagnostic',mod.PROOF,mod.PROOF_SHA,mod.SOURCE_KIND)

    def test_execute_revalidates_through_actual_v3_v1_chain_before_runner_boundary(self):
        # Keep V3._execute and V1.execute real. Stub only the V20 execute
        # boundary after its saved-plan prepare revalidation, before any launch.
        v2,startup,metric=mod.v3.modules();v1,_=v2._modules()
        old_modules=mod.v3.modules;old_v2_modules=v2._modules;old_load_base=mod.v3.load_base
        observed=[]
        def intercepted_load(version):
            base,verifier,*rest=old_load_base(version)
            original_execute=base.execute
            def no_native_runner_boundary(path,pin):
                plan=json.loads(Path(path).read_text(encoding='utf-8-sig'))
                rebuilt=base.prepare(Path(plan['output']),Path(plan['candidate']),plan['candidate_sha256'],
                    Path(plan['schedule']),plan['kind'],Path(plan['proof']),plan['proof_sha256'],plan['source_kind'])
                self.assertEqual(rebuilt,plan)
                observed.append((version,plan['recovery_context_admission']['expected_nvidia_event_record_id'],
                                 plan['startup_claimed_tick_contract'],plan['root_only_metric_sha256']))
                return {'runner_boundary_stubbed':True}
            base.execute=no_native_runner_boundary
            return base,verifier,*rest
        v2._modules=lambda:(v1,startup)
        mod.v3.modules=lambda:(v2,startup,metric)
        mod.v3.load_base=intercepted_load
        try:
            got=mod.execute(PLAN,mod.sha(PLAN),mod.MANIFEST,mod.MANIFEST_SHA)
            self.assertEqual(got,{'runner_boundary_stubbed':True})
            self.assertEqual(observed,[('v20',76277,[0,1],
                '4ADD0B96732825ECD5E327204042A4AE3A793499D9CAC40015C28E30D38E0639')])
        finally:
            v2._modules=old_v2_modules;mod.v3.modules=old_modules;mod.v3.load_base=old_load_base

    def test_wrong_plan_hash_rejected_before_v3_execute(self):
        old=mod.v3._execute;calls=[]
        mod.v3._execute=lambda *a:(calls.append(1) or None)
        try:
            with self.assertRaisesRegex(ValueError,'Reviewed derived-scalar plan hash'):
                mod.execute(PLAN,'0'*64,mod.MANIFEST,mod.MANIFEST_SHA)
        finally:mod.v3._execute=old
        self.assertEqual(calls,[])

if __name__=='__main__':unittest.main(verbosity=2)




