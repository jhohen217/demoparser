import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
SCRIPT=HERE/'run_corrected_combined_noimage_14188_v17.py'
ROOT=HERE.parents[2]
DEMO=ROOT/'.scratch/awp-sequence-age-applied-198f-v1/awp-sequence-age-applied.dem'
DEMO_SHA='AC60548A843C222663E123997003F26BAFDC16B5B896841FAD8113E1A08EF3C9'
spec=importlib.util.spec_from_file_location('noimage_v17_test',SCRIPT)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
class AC605PlanTests(unittest.TestCase):
    def fresh(self):
        return module.prepare(ROOT/'.scratch/noimage-v17-test-output-not-created',DEMO,DEMO_SHA)
    def test_actual_prepare_binds_ac605_and_preserves_198f_as_ancestry(self):
        plan=self.fresh()
        self.assertEqual(plan['schema'],'corrected-combined-noimage-native-plan.14188.v17')
        self.assertEqual(plan['candidate_sha256'],DEMO_SHA)
        self.assertEqual(plan['fresh_graft_admission']['candidate_sha256'],module.BASE_DEMO_SHA)
        adm=plan['derived_candidate_admission']
        self.assertEqual(adm['candidate_sha256'],DEMO_SHA)
        self.assertEqual(adm['base_six_stage_sha256'],module.BASE_DEMO_SHA)
        proof=adm['two_field_derivation']
        self.assertEqual(proof['applied_write_count'],308)
        self.assertEqual(proof['resident_changed_cells'],306)
        self.assertEqual(proof['target_ticks'],[1549,1701])
        self.assertEqual(proof['restore_tick'],1702)
        self.assertIs(proof['native_success_inherited'],False)
        self.assertIs(proof['physical_acceptance'],False)
        self.assertEqual(plan['checkpoint_seeks'],[600,2000,5200,3900,7750])
        self.assertEqual(plan['runtime_settings'],{'fps_max':30,'windowed':True,'width':1280,'height':720})
        self.assertEqual(plan['census_sha256'],module.CENSUS_SHA)
        self.assertIs(plan['acceptance'],False)
        self.assertFalse(Path(plan['output']).exists())
    def test_plan_validation_rehashes_pins_without_rederiving(self):
        plan=self.fresh()
        with patch.object(module,'verify_ac605_derivation',side_effect=AssertionError('large derivation rerun')):
            self.assertIs(module.validate_prepared_plan(plan),plan)
    def test_mutated_plan_scope_rejected(self):
        plan=self.fresh();plan['runtime_settings']['width']=2560
        with self.assertRaisesRegex(ValueError,'Prepared AC605 plan scope differs'):
            module.validate_prepared_plan(plan)
    def test_mutated_pinned_input_rejected(self):
        plan=self.fresh();plan['pins'][str(module.CENSUS)]='0'*64
        with self.assertRaisesRegex(ValueError,'Prepared input pin changed'):
            module.validate_prepared_plan(plan)
if __name__=='__main__':unittest.main(verbosity=2)
